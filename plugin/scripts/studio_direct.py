"""Run a GitHub Deploy Studio release directly in OCI Resource Manager."""

import argparse
import configparser
from contextlib import contextmanager
from datetime import datetime, timezone
from getpass import getpass
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import stat
import tempfile
import time

import oci
import httpx
from oci.pagination import list_call_get_all_results
from oci.resource_manager import models

from direct_contract import Contract, synthetic_secret
from direct_protected import (
    WALLET_VARIABLES, private_bytes, read_plan_secrets, require_matching_plan_secrets, runtime_files, stage_bytes,
    staged_operator_config, wallet_from_state,
)
from direct_release import REFERENCE_SHA, Release, SHA, analyzer_reference

WORK_DIRECTORY = ".oci-deploy-studio"
TERMINAL = {"SUCCEEDED", "FAILED", "CANCELED"}
PROFILE_FIELDS = ("tenancy", "user", "fingerprint", "region", "key_file", "pass_phrase")
RESOURCE_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,127}")
RESOURCE_ACTIONS = frozenset({"create", "read", "update", "delete", "forget"})
MAX_PLAN_RESOURCES = 100
FORM_OPTION_SOURCES = {"oci_available_autonomous_databases", "oci_genai_chat_models"}
PLAN_ONLY_TAG = "deploy-studio-plan-only"


def show(value):
    print(json.dumps(value, ensure_ascii=True), flush=True)


def local_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or getattr(metadata, "st_reparse_tag", 0):
        raise ValueError(f"Use a real directory for OCI Deploy Studio: {path}")
    return path


def workspace_directory(name):
    workspace = local_directory(Path.cwd() / WORK_DIRECTORY)
    try:
        with (workspace / ".gitignore").open("x", encoding="utf-8") as ignore:
            ignore.write("*\n")
    except FileExistsError:
        pass
    return local_directory(workspace / name)


def source_scratch():
    return tempfile.TemporaryDirectory(prefix="source-", dir=workspace_directory("tmp"))


def read_object(path):
    if path.stat().st_size > 65536:
        raise ValueError("The input file exceeds 64 KiB.")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object.")
    return value


def prompt_secret(label):
    if not sys.stdin.isatty():
        raise ValueError("Enter OCI application secrets in the CLI's private terminal prompt.")
    return getpass(f"{label}: ")


def credentials(args):
    path = Path(args.config).expanduser().resolve(strict=True)
    config = oci.config.from_file(str(path), args.profile)
    key = Path(config["key_file"]).expanduser()
    config["key_file"] = str((path.parent / key).resolve(strict=True))
    if args.region:
        config["region"] = args.region
    oci.config.validate_config(config)
    return config


@contextmanager
def operator_credentials(args):
    if not getattr(args, "operator_key", None):
        yield credentials(args)
        return
    with staged_operator_config(Path(args.config), args.operator_key, args.profile) as config:
        yield credentials(argparse.Namespace(config=config, profile="DEFAULT", region=args.region))


def compartment(config, selector):
    identity = oci.identity.IdentityClient(config)
    tenancy = config["tenancy"]
    if selector == tenancy:
        return {"id": tenancy, "name": identity.get_tenancy(tenancy).data.name}
    if selector.startswith("ocid1.compartment."):
        records = [identity.get_compartment(selector).data]
    else:
        records = list_call_get_all_results(
            identity.list_compartments, tenancy, name=selector, compartment_id_in_subtree=True,
            access_level="ACCESSIBLE", lifecycle_state="ACTIVE",
        ).data
    if len(records) != 1 or records[0].lifecycle_state != "ACTIVE":
        raise ValueError("Select one active compartment by exact name or OCID.")
    return {"id": records[0].id, "name": records[0].name}


def accessible_compartments(identity, tenancy):
    return list_call_get_all_results(
        identity.list_compartments, tenancy, compartment_id_in_subtree=True,
        access_level="ACCESSIBLE", lifecycle_state="ACTIVE",
    ).data


def compartment_inventory(config):
    identity = oci.identity.IdentityClient(config)
    tenancy = config["tenancy"]
    items = {
        item.id: {"value": item.id, "label": item.name, "parentValue": item.compartment_id}
        for item in accessible_compartments(identity, tenancy)
        if item.id and item.name and item.lifecycle_state == "ACTIVE" and item.is_accessible is not False
    }
    try:
        tenancy_name = (identity.get_tenancy(tenancy).data.name or "").strip()
    except oci.exceptions.ServiceError as exc:
        if exc.status not in {403, 404}:
            raise
    else:
        label = f"Root tenancy ({tenancy_name})" if tenancy_name else "Root tenancy"
        items[tenancy] = {"value": tenancy, "label": label, "parentValue": None}

    for item in items.values():
        if item["parentValue"] not in items:
            item["parentValue"] = None

    for item in items.values():
        path = [item["label"]]
        seen = {item["value"]}
        parent = item["parentValue"]
        while parent is not None:
            if parent in seen:
                raise ValueError("OCI returned a cycle in the compartment hierarchy.")
            seen.add(parent)
            path.append(items[parent]["label"])
            parent = items[parent]["parentValue"]
        item["path"] = list(reversed(path))

    ordered = sorted(items.values(), key=lambda item: (tuple(label.casefold() for label in item["path"]), item["value"]))
    return {"region": config["region"], "items": ordered}


def inventory(args, config):
    if args.compartments_json:
        if args.vcn:
            raise ValueError("--compartments-json cannot be combined with --vcn.")
        if args.form_options:
            raise ValueError("--compartments-json cannot be combined with --form-options.")
        return compartment_inventory(config)
    if args.form_options:
        return form_options(args, config)
    if not args.compartment:
        result = accessible_compartments(oci.identity.IdentityClient(config), config["tenancy"])
        return [{"id": item.id, "name": item.name} for item in result]
    target = compartment(config, args.compartment)
    network = oci.core.VirtualNetworkClient(config)
    if not args.vcn:
        result = list_call_get_all_results(network.list_vcns, target["id"], lifecycle_state="AVAILABLE").data
        return [{"id": item.id, "name": item.display_name, "cidrs": item.cidr_blocks} for item in result]
    result = list_call_get_all_results(
        network.list_subnets, target["id"], vcn_id=args.vcn, lifecycle_state="AVAILABLE",
    ).data
    return [{"id": item.id, "name": item.display_name, "cidr": item.cidr_block}
            for item in result if item.prohibit_public_ip_on_vnic]


def available_databases(config, target):
    client = oci.database.DatabaseClient(config)
    databases = list_call_get_all_results(client.list_autonomous_databases,
                                         compartment_id=target, lifecycle_state="AVAILABLE").data
    workloads = {"DW": "Lakehouse", "LH": "Lakehouse", "OLTP": "Transaction Processing"}
    return [{"value": db.id, "label": f"{db.display_name or db.db_name or db.id} · {workloads[db.db_workload]} · {db.db_version}"}
            for db in databases if db.id and db.lifecycle_state == "AVAILABLE" and db.db_workload in workloads
            and db.db_version in {"19c", "23ai", "26ai"}]


def active_chat_models(config):
    client = oci.generative_ai.GenerativeAiClient(config)
    data = list_call_get_all_results(client.list_models, config["tenancy"],
                                     capability=["CHAT"], lifecycle_state="ACTIVE").data
    now = datetime.now(timezone.utc)
    items = []
    for model in getattr(data, "items", data):
        retired = model.time_on_demand_retired
        if retired is not None and retired.tzinfo is None:
            retired = retired.replace(tzinfo=timezone.utc)
        if (not model.id or model.lifecycle_state != "ACTIVE" or model.type != "BASE"
                or "CHAT" not in (model.capabilities or []) or model.base_model_id or model.compartment_id
                or model.time_deprecated or (retired and retired <= now)):
            continue
        label = " · ".join(filter(None, (model.display_name or model.id, model.version, model.vendor)))
        items.append({"value": model.id, "label": label})
    return items


def form_options(args, config):
    source = args.form_options
    if args.vcn:
        raise ValueError("--form-options cannot be combined with --vcn.")
    if source == "oci_available_autonomous_databases":
        if not args.compartment:
            raise ValueError("Autonomous Database options require --compartment.")
        items = available_databases(config, compartment(config, args.compartment)["id"])
    else:
        items = active_chat_models(config)
    return {"region": config["region"], "source": source,
            "items": sorted(items, key=lambda item: (item["label"].casefold(), item["value"]))}


def write_json(path, value, *, exclusive=False):
    with path.open("x" if exclusive else "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=True)
        stream.write("\n")


def run_hook(contract, release, workdir, config, name, context, private, *, protected_files=None, verify_runtime=False):
    hook = contract.hook(name)
    if not hook:
        return {}
    assets = hook.get("release_assets", [])
    if assets and not verify_runtime:
        assets_root = workdir / "release-assets"
        assets_root.mkdir(exist_ok=True)
        context = {**context, "release_assets": release.release_assets(assets, assets_root / name)}
    with tempfile.TemporaryDirectory(prefix="oci-studio-hook-") as private_dir:
        folder = Path(private_dir)
        context_path, private_path, output_path = (folder / filename for filename in ("context.json", "inputs.json", "result.json"))
        stage_bytes(context_path, json.dumps(context, ensure_ascii=True).encode())
        requested = {key: private[key] for key in hook.get("secret_inputs", []) if key in private}
        stage_bytes(private_path, json.dumps({"inputs": requested}, ensure_ascii=True).encode())
        env = {key: value for key, value in os.environ.items()
               if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"}}
        env.update(repository_root=str(contract.root), PYTHONPATH=str(contract.root),
                   DEPLOY_STUDIO_CONTEXT=str(context_path), DEPLOY_STUDIO_SECRETS=str(private_path),
                   DEPLOY_STUDIO_OUTPUT=str(output_path), DEPLOY_STUDIO_RESULT=str(output_path))
        if hook.get("requires_oci_credentials"):
            profile = configparser.ConfigParser(interpolation=None)
            profile["DEFAULT"] = {key: config[key] for key in PROFILE_FIELDS if config.get(key)}
            config_path = folder / "config"
            key_path = config["key_file"]
            if protected_files is not None:
                key_path = folder / "operator.pem"
                stage_bytes(key_path, private_bytes(config["key_file"], 16384))
                profile["DEFAULT"]["key_file"] = str(key_path)
            stream = io.StringIO()
            profile.write(stream)
            stage_bytes(config_path, stream.getvalue().encode())
            env.update(DEPLOY_STUDIO_OCI_CONFIG=str(config_path), DEPLOY_STUDIO_OCI_KEY=str(key_path))
        for variable, data in (protected_files or {}).items():
            path = folder / variable
            stage_bytes(path, data)
            env[variable] = str(path)
        command = [sys.executable, "-B", str(contract.entrypoint(name))]
        if verify_runtime:
            command.append("--preflight")
        show({"phase": "verify_runtime" if verify_runtime else name})
        result = subprocess.run(command,
                                cwd=contract.root, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=hook.get("timeout_seconds", 120))
        if verify_runtime:
            if result.returncode:
                raise ValueError("Protected runtime preflight failed. Check the distinct OCI identity and signing key.")
            return {}
        value = read_object(output_path) if output_path.exists() else {}
        if result.returncode or any(event.get("status") == "failed" or event.get("level") == "error"
                                    for event in value.get("events", [])):
            raise ValueError(f"Release {name} failed. Check the release requirements and OCI access.")
        return value


def prepared_variables(contract, result):
    expected = contract.hook("prepare").get("output_variables", {})
    values = result.get("variables", {})
    patterns = {"ocid": r"ocid1\.[a-z0-9]+\.[a-z0-9.-]{5,500}", "sha256": r"sha256:[a-f0-9]{64}"}
    if values.keys() != expected.keys() or any(
        expected[key] not in patterns or not isinstance(value, str)
        or not re.fullmatch(patterns[expected[key]], value) for key, value in values.items()
    ):
        raise ValueError("Release preparation returned invalid values.")
    return values


def job_details(stack, label, operation, plan_id=None):
    details = (models.CreatePlanJobOperationDetails() if operation == "PLAN"
               else models.CreateApplyJobOperationDetails(execution_plan_strategy="FROM_PLAN_JOB_ID",
                                                          execution_plan_job_id=plan_id))
    return models.CreateJobDetails(stack_id=stack, display_name=label, operation=operation, job_operation_details=details)


def wait(client, identifier, timeout):
    deadline = time.monotonic() + timeout
    previous = None
    while True:
        job = client.get_job(identifier).data
        if previous != job.lifecycle_state:
            show({"job_id": identifier, "operation": job.operation, "state": job.lifecycle_state})
            previous = job.lifecycle_state
        if job.lifecycle_state in TERMINAL:
            return job
        if time.monotonic() >= deadline:
            raise TimeoutError("OCI job is still running. Use status with the saved receipt.")
        time.sleep(5)


def download_json(response):
    data = response.data
    try:
        payload = data.content if not isinstance(data, bytes) else data
        if len(payload) > 32 * 1024**2:
            raise ValueError("Terraform result is too large.")
        return json.loads(payload)
    finally:
        if hasattr(data, "close"):
            data.close()


def required_success(job, operation):
    if job.operation != operation or job.lifecycle_state != "SUCCEEDED":
        error = getattr(getattr(job, "failure_details", None), "code", None)
        reason = f" ({error})" if isinstance(error, str) and re.fullmatch(r"[A-Za-z0-9_]{1,100}", error) else ""
        raise ValueError(f"OCI {operation} ended with {job.lifecycle_state}{reason}. Inspect the job in OCI.")


def plan_data(client, job_id):
    data = download_json(client.get_job_tf_plan(job_id, tf_plan_format="JSON"))
    if (not re.fullmatch(r"1\.[0-9]+", data.get("format_version", ""))
            or data.get("errored") or data.get("complete") is False or data.get("deferred_changes")):
        raise ValueError("OCI returned an unsupported or incomplete Terraform plan.")
    return data


def plan_actions(data):
    counts = {}
    for change in data.get("resource_changes", []):
        action = "/".join(change["change"]["actions"])
        counts[action] = counts.get(action, 0) + 1
    return counts


def visible_change_actions(actions):
    return (isinstance(actions, list) and 1 <= len(actions) <= 2
            and all(isinstance(action, str) and action in RESOURCE_ACTIONS for action in actions))


def plan_resources(data):
    resources = []
    for change in data.get("resource_changes", []):
        kind, name = change.get("type"), change.get("name")
        actions = change["change"]["actions"]
        if (not all(isinstance(value, str) and RESOURCE_IDENTIFIER.fullmatch(value) for value in (kind, name))
                or not visible_change_actions(actions)):
            continue
        resources.append({"type": kind, "name": name, "actions": actions})
        if len(resources) == MAX_PLAN_RESOURCES:
            break
    return resources


def context_for(receipt):
    return {"schema_version": 1, "deployment_id": receipt["deployment"], "project_id": receipt["project"],
            "source": {key: receipt[key] for key in ("repository", "ref", "commit_sha")},
            "region": receipt["region"], "compartment_mode": "existing", "inputs": receipt["inputs"]}


def protected_plan_values(args, contract):
    if not args.secrets_file:
        return None
    if not contract.protected_wallet or not args.allow_resource_manager_secrets:
        raise ValueError("The protected PLAN secret file requires an opted-in protected wallet release.")
    return read_plan_secrets(args.secrets_file)


def plan_inputs(args, contract, reference_plan):
    supplied = read_object(args.inputs) if args.inputs else {}
    if reference_plan:
        return contract.inputs(supplied, lambda _: synthetic_secret())
    return contract.inputs(supplied, prompt_secret, test_secrets=args.generate_test_secrets,
                           secret_values=protected_plan_values(args, contract))


def show_plan_result(client, receipt, private, timeout):
    job_id = receipt["plan_job"]
    finished = wait(client, job_id, timeout)
    required_success(finished, "PLAN")
    if finished.stack_id != receipt["stack"]:
        raise ValueError("Resource Manager returned a PLAN for a different stack.")
    data = plan_data(client, job_id)
    if receipt.get("protected_wallet") and not receipt["test_secrets"]:
        require_matching_plan_secrets(data, private)
    result = {"plan_actions": plan_actions(data), "plan_resources": plan_resources(data)}
    if receipt.get("plan_only"):
        result["plan_only"] = True
    show(result)


def plan(args, release, contract, folder, config, *, reference_plan=False):
    if contract.hook("prepare") and not args.prepare_release:
        raise ValueError("This release requires preparation before PLAN. Review its effects and pass --prepare-release explicitly.")
    public, private, variables = plan_inputs(args, contract, reference_plan)
    target = compartment(config, args.compartment)
    files = runtime_files(args) if contract.protected_wallet and not reference_plan else None
    if files is not None:
        run_hook(contract, release, folder, config, "post_apply", {}, {}, protected_files=files, verify_runtime=True)
    namespace = oci.object_storage.ObjectStorageClient(config).get_namespace().data
    deploy_id = "dep_" + secrets.token_hex(8)
    receipt = {"deployment": deploy_id, "project": contract.project, "repository": release.url,
               "ref": release.tag, "commit_sha": release.sha, "compartment": target, "region": config["region"],
               "tenancy": config["tenancy"], "inputs": public, "test_secrets": args.generate_test_secrets,
               "tags": {"deploy-studio-run": deploy_id, "deploy-studio-sha": release.sha}}
    if reference_plan:
        receipt["plan_only"] = True
        receipt["tags"][PLAN_ONLY_TAG] = "true"
    elif contract.protected_wallet:
        receipt["protected_wallet"] = True
        receipt["tags"].update(project="cloudtechnext-launchpad", catalog_item=contract.project, deployment=deploy_id)
    prepare = contract.hook("prepare")
    if prepare.get("owned_container_repository"):
        receipt["owned_container_repository"] = {
            "name": f"ctn-{deploy_id[4:]}-function",
            "freeform_tags": {"ctn_deployment_id": deploy_id, "ctn_owner": secrets.token_hex(16)},
        }
    receipt_path = args.receipt or workspace_directory("runs") / f"{deploy_id}.json"
    write_json(receipt_path, receipt, exclusive=True)
    show({"receipt": str(receipt_path.resolve())})
    show({key: receipt[key] for key in ("project", "ref", "commit_sha", "region", "compartment", "inputs")})
    context = context_for(receipt)
    preflight = contract.hook("preflight")
    result = (run_hook(contract, release, folder, config, "preflight", {**context, "compartment": target["id"]}, private)
              if preflight else {})
    derived = result.get("inputs", {})
    if (set(derived) - set(preflight.get("output_inputs", [])) or set(derived) & variables.keys()
            or any(not isinstance(value, str) for value in derived.values())):
        raise ValueError("Preflight returned unexpected Terraform inputs.")
    variables.update(derived)
    prepare_context = {**context, "compartment_id": target["id"], "namespace": namespace, "ref": release.tag,
                       "commit_sha": release.sha, "repository": release.url}
    if "owned_container_repository" in receipt:
        prepare_context["owned_container_repository"] = receipt["owned_container_repository"]
        show({"preparation_repository": receipt["owned_container_repository"]["name"]})
    result = run_hook(contract, release, folder, config, "prepare", prepare_context, {}) if prepare else {}
    variables.update(prepared_variables(contract, result))
    common = {"tenancy_ocid": config["tenancy"], "compartment_ocid": target["id"], "region": config["region"],
              "objectstorage_namespace": namespace, "deployment_suffix": deploy_id[-8:], "source_commit_sha": release.sha}
    if reference_plan:
        common.update(source_repo_url=release.url, source_ref=release.tag)
    variables.update({key: value for key, value in common.items() if key in contract.declared})
    if contract.protected_wallet:
        variables.update({key: private[key] for key in WALLET_VARIABLES})
    client = oci.resource_manager.ResourceManagerClient(config)
    stack = client.create_stack(models.CreateStackDetails(
        compartment_id=target["id"], display_name=f"ctn-direct-{deploy_id[-8:]}",
        description=f"{contract.project} {release.tag} {release.sha}",
        config_source=models.CreateZipUploadConfigSourceDetails(zip_file_base64_encoded=contract.archive()),
        variables=variables, freeform_tags=receipt["tags"],
    ), opc_retry_token=deploy_id + "-stack").data
    receipt["stack"] = stack.id
    write_json(receipt_path, receipt)
    show({"stack_id": stack.id})
    job = client.create_job(job_details(stack.id, f"{deploy_id}-plan", "PLAN"),
                            opc_retry_token=deploy_id + "-plan").data
    receipt["plan_job"] = job.id
    write_json(receipt_path, receipt)
    show({"plan_job": job.id})
    show_plan_result(client, receipt, private, args.timeout)


def checked_stack(config, receipt, *, applying=False):
    if (config["tenancy"], config["region"]) != (receipt["tenancy"], receipt["region"]):
        raise ValueError("The OCI profile and region must match the saved receipt.")
    client = oci.resource_manager.ResourceManagerClient(config)
    stack = client.get_stack(receipt["stack"]).data
    tags = stack.freeform_tags or {}
    if applying and (tags.get(PLAN_ONLY_TAG) == "true" or tags.get("deploy-studio-sha") == REFERENCE_SHA):
        raise ValueError("The reviewed Analyzer reference is restricted to PLAN.")
    if (stack.compartment_id != receipt["compartment"]["id"]
            or any(tags.get(key) != value for key, value in receipt["tags"].items())):
        raise ValueError("OCI stack does not match the saved deployment.")
    return client


def stack_jobs(client, receipt):
    return list_call_get_all_results(
        client.list_jobs, compartment_id=receipt["compartment"]["id"], stack_id=receipt["stack"],
    ).data


def approved_plan(args, receipt, client):
    if receipt.get("plan_only") or receipt.get("commit_sha") == REFERENCE_SHA:
        raise ValueError("The reviewed Analyzer reference is restricted to PLAN.")
    identifier = receipt["plan_job"]
    if receipt["test_secrets"] or args.approve_plan != identifier:
        raise ValueError("Apply requires approval of this exact non-test PLAN job.")
    job = client.get_job(identifier).data
    required_success(job, "PLAN")
    if job.stack_id != receipt["stack"]:
        raise ValueError("The approved plan belongs to a different stack.")
    jobs = stack_jobs(client, receipt)
    if any(item.operation in {"APPLY", "DESTROY"} or item.lifecycle_state not in TERMINAL for item in jobs):
        raise ValueError("This stack already has an apply, destroy or active job. Check status.")
    plans = [item for item in jobs if item.operation == "PLAN"]
    if not plans or max(plans, key=lambda item: item.time_created).id != identifier:
        raise ValueError("The approved job is no longer the latest PLAN for the stack.")
    return identifier


def apply(args, receipt, config, client):
    identifier = approved_plan(args, receipt, client)
    data = plan_data(client, identifier)
    show({"plan_actions": plan_actions(data)})
    with source_scratch() as temp:
        folder = Path(temp)
        release = Release(receipt["repository"], receipt["ref"], folder)
        if release.sha != receipt["commit_sha"]:
            raise ValueError("The release tag changed after PLAN.")
        contract = Contract(release.root)
        contract.check_supported(allow_protected_wallet=receipt.get("protected_wallet") is True)
        _, private, _ = contract.inputs(receipt["inputs"], prompt_secret)
        files = None
        if contract.protected_wallet:
            require_matching_plan_secrets(data, private)
            files = runtime_files(args)
            run_hook(contract, release, folder, config, "post_apply", {}, {}, protected_files=files, verify_runtime=True)
        if contract.hook("post_apply"):
            for asset in contract.hook("post_apply").get("release_assets", []):
                if asset.get("download"):
                    raise ValueError("Post-apply downloads are not supported for direct execution.")
        claim = args.receipt.with_name(f"{args.receipt.name}.apply")
        write_json(claim, {"plan_job": identifier}, exclusive=True)
        apply_job = client.create_job(
            job_details(receipt["stack"], f"{receipt['deployment']}-apply", "APPLY", identifier),
            opc_retry_token=receipt["deployment"] + "-apply",
        ).data
        receipt["apply_job"] = apply_job.id
        receipt["post_apply"] = "pending" if contract.hook("post_apply") else "not_required"
        write_json(args.receipt, receipt)
        required_success(wait(client, apply_job.id, args.timeout), "APPLY")
        if contract.hook("post_apply"):
            if files is not None:
                state = download_json(client.get_job_tf_state(apply_job.id))
                files["DEPLOY_STUDIO_ADB_WALLET"] = wallet_from_state(state)
            else:
                state = download_json(client.get_stack_tf_state(receipt["stack"]))
            outputs = {key: value["value"] for key, value in state["outputs"].items()
                       if key in contract.manifest["outputs"]}
            context = {**context_for(receipt), "compartment": receipt["compartment"], "terraform_outputs": outputs}
            run_hook(contract, release, folder, config, "post_apply", context, private, protected_files=files)
            receipt["post_apply"] = "succeeded"
            write_json(args.receipt, receipt)
            show({"post_apply": "SUCCEEDED"})


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("inspect", "download", "plan"):
        command = commands.add_parser(name)
        command.add_argument("repository")
        command.add_argument("tag")
    commands.choices["download"].add_argument("destination", type=Path)
    commands.choices["inspect"].add_argument("--form-json", action="store_true",
                                             help="Show the public form contract for this release.")
    for name in ("inventory", "plan", "status", "apply"):
        command = commands.choices.get(name) or commands.add_parser(name)
        command.add_argument("--config", default="~/.oci/config")
        command.add_argument("--profile", default="DEFAULT")
        command.add_argument("--region")
        if name != "apply":
            command.add_argument("--operator-key", type=Path, help="Uploaded operator PEM for a private Linux run.")
        if name != "inventory":
            command.add_argument("--receipt", type=Path, required=name != "plan")
    inventory_command = commands.choices["inventory"]
    compartment_mode = inventory_command.add_mutually_exclusive_group()
    compartment_mode.add_argument("--compartment")
    compartment_mode.add_argument("--compartments-json", action="store_true",
                                  help="List the compartment hierarchy as JSON for a local selector.")
    inventory_command.add_argument("--form-options", choices=sorted(FORM_OPTION_SOURCES))
    inventory_command.add_argument("--vcn")
    plan_command = commands.choices["plan"]
    plan_command.add_argument("--compartment", required=True)
    plan_command.add_argument("--trust-source", required=True)
    plan_command.add_argument("--inputs", type=Path)
    plan_command.add_argument("--prepare-release", action="store_true")
    secret_source = plan_command.add_mutually_exclusive_group()
    secret_source.add_argument("--generate-test-secrets", action="store_true")
    secret_source.add_argument("--secrets-file", type=Path,
                               help="Read active secret fields from a private JSON file on the Linux executor.")
    secret_source.add_argument("--reference-plan", action="store_true",
                               help="Plan the reviewed Select AI Analyzer v1.0.17 with disposable database inputs.")
    plan_command.add_argument("--allow-resource-manager-secrets", action="store_true",
                              help="Allow this supported wallet release to send sensitive variables to Resource Manager.")
    plan_command.add_argument("--timeout", type=int, default=900)
    apply_command = commands.choices["apply"]
    apply_command.add_argument("--approve-plan", required=True)
    for command in (plan_command, apply_command):
        command.add_argument("--runtime-oci-identity", type=Path)
        command.add_argument("--runtime-oci-key", type=Path)
    apply_command.add_argument("--timeout", type=int, default=900)
    return cli


def download_project(release, destination):
    workspace = Path.cwd()
    if destination.name in {"", WORK_DIRECTORY} or destination.parent.resolve() != workspace:
        raise ValueError("Choose a new project folder directly inside the current workspace.")
    destination = workspace / destination.name
    shutil.copytree(release.root, destination)
    show({"destination": str(destination), "repository": release.url, "ref": release.tag, "commit_sha": release.sha})


def inspect_release(release, contract, form_json):
    if not form_json:
        return {"project": contract.project, "commit_sha": release.sha, "fields": contract.options(),
                "hooks": {name: contract.hook(name).get("entrypoint") for name in ("preflight", "prepare", "post_apply")},
                "assets": sorted(release.assets)}
    reference_plan = analyzer_reference(release)
    modes = [mode for mode in contract.manifest["capabilities"]["compartment_modes"] if mode == "existing"]
    return {"schema_version": 1, "manifest_version": 2, "project": contract.project,
            "repository": release.url, "ref": release.tag, "commit_sha": release.sha,
            "form": contract.public_form(reference_plan=reference_plan),
            "plan": {"compartment_modes": modes, "reference_plan_only": reference_plan,
                     "protected_wallet": contract.protected_wallet and not reference_plan,
                     "inventory_sources": sorted(FORM_OPTION_SOURCES)}}


def check_plan_source(args, release, contract):
    if not SHA.fullmatch(args.trust_source) or args.trust_source != release.sha:
        raise ValueError("Review the source and supply its exact commit SHA with --trust-source.")
    is_reference = analyzer_reference(release)
    if args.reference_plan:
        if not is_reference:
            raise ValueError("Reference PLAN requires the reviewed Select AI Analyzer v1.0.17 release and SHA.")
        extra = (args.allow_resource_manager_secrets, args.prepare_release, args.runtime_oci_identity, args.runtime_oci_key)
        if not args.operator_key or any(extra):
            raise ValueError("Reference PLAN requires the uploaded operator key and public inputs only.")
        contract.check_reference_plan()
    else:
        if is_reference:
            raise ValueError("Use --reference-plan for the reviewed Select AI Analyzer v1.0.17 release.")
        contract.check_supported(allow_protected_wallet=args.allow_resource_manager_secrets)


def run_release_command(args):
    with source_scratch() as temp:
        folder = Path(temp)
        release = Release(args.repository, args.tag, folder)
        contract = Contract(release.root)
        if args.command == "download":
            download_project(release, args.destination)
        elif args.command == "inspect":
            show(inspect_release(release, contract, args.form_json))
        else:
            check_plan_source(args, release, contract)
            with operator_credentials(args) as config:
                plan(args, release, contract, folder, config, reference_plan=args.reference_plan)


def main(args):
    if args.command in {"inspect", "download", "plan"}:
        run_release_command(args)
        return
    with operator_credentials(args) as config:
        if args.command == "inventory":
            show(inventory(args, config))
            return
        receipt = read_object(args.receipt)
        client = checked_stack(config, receipt, applying=args.command == "apply")
        if args.command == "status":
            show({"jobs": [{"job_id": job.id, "operation": job.operation, "status": job.lifecycle_state}
                           for job in stack_jobs(client, receipt)], "post_apply": receipt.get("post_apply")})
        else:
            apply(args, receipt, config, client)


if __name__ == "__main__":
    try:
        main(parser().parse_args())
    except oci.exceptions.ServiceError as exc:
        sys.exit(f"OCI {exc.operation_name}: HTTP {exc.status} {exc.code} (request {exc.request_id})")
    except httpx.HTTPStatusError as exc:
        sys.exit(f"GitHub request failed: HTTP {exc.response.status_code}")
    except httpx.RequestError as exc:
        sys.exit(f"GitHub request failed: {type(exc).__name__}")
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
        sys.exit("Invalid Deploy Studio manifest, hook result or receipt.")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
