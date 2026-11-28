"""Generate and check the repository-owned contract for OCI Deploy Studio."""

import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata

from project_presentation import expected_tags, presentation_differences
from studio_verification import check_backends, verify_release, verify_studio


TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
PROJECT_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
GITHUB_REPO = re.compile(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
BUCKET_PATTERN = r"^[A-Za-z0-9_.-]{1,128}$"
LAYERS = ("landing", "bronze", "silver", "gold")
BUCKET_MODES = ("Create new bucket", "Use existing bucket")
STEPS = (
    ("queue", "Queue"),
    ("credentials", "Verify OCI credentials"),
    ("compartment", "Resolve compartment"),
    ("stack", "Resource Manager stack"),
    ("plan", "Terraform plan"),
    ("apply", "Terraform apply"),
    ("complete", "Complete"),
)


def project_id(title):
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")


def options(new, existing):
    return [{"value": "new", "label": new}, {"value": "existing", "label": existing}]


def control(name, label, **attributes):
    return {"kind": "control", "name": name, "label": label, **attributes}


def base_groups(modes):
    compartment_labels = options("New compartment", "Existing compartment")
    return [
        {"id": "credentials", "title": "OCI credentials", "items": [
            control("oci_config", "OCI config"), control("oci_key", "API private key"),
        ]},
        {"id": "services", "title": "Services to deploy", "items": [
            control("oci_region", "OCI Region", span=2),
            control("compartment_mode", "Compartment mode", options=[
                entry for entry in compartment_labels if entry["value"] in modes
            ]),
            control("new_compartment", "New compartment name"),
            control("existing_compartment", "Existing compartment"),
        ]},
    ]


def mode(name, label, labels):
    return {
        "name": name, "label": label, "type": "select", "required": True,
        "default": "new", "options": options(*labels),
    }


def visible_field(name, label, field_type, controller, value, **attributes):
    return {
        "name": name, "label": label, "type": field_type, "required": True,
        "visible_when": {"field": controller, "equals": value}, **attributes,
    }


def aidp_fields(slug):
    default_name = slug.replace("-", "_")
    if not default_name.startswith("aidp_"):
        default_name = "aidp_" + default_name
    return [
        mode("aidp_mode", "Services mode", ("Create new AIDP", "Use existing AIDP")),
        visible_field("aidp_display_name", "New AIDP name", "text", "aidp_mode", "new",
                      default=default_name, pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,99}$"),
        visible_field("existing_ai_data_platform_ocid", "Existing AIDP", "select",
                      "aidp_mode", "existing", options_source="oci_aidp_platforms",
                      pattern=r"^ocid1\.aidataplatform\.[A-Za-z0-9_.-]+$"),
        visible_field("existing_workspace_key", "Existing workspace", "select",
                      "aidp_mode", "existing", options_source="oci_aidp_workspaces",
                      pattern=r"^[A-Za-z0-9_.-]{1,128}$"),
    ]


def bucket_fields(key, names, default_name):
    mode_name, new_name, existing_name = names
    label = "Bucket" if key == "storage" else f"{key.title()} bucket"
    return [
        mode(mode_name, label + " mode", BUCKET_MODES),
        visible_field(new_name, f"New {label.lower()} name", "text",
                      mode_name, "new", default=default_name, pattern=BUCKET_PATTERN),
        visible_field(existing_name, f"Existing {label.lower()}", "select",
                      mode_name, "existing", options_source="oci_active_buckets", pattern=BUCKET_PATTERN),
    ]


def add_group(form, key, title, fields):
    form["fields"].extend(fields)
    form["groups"].append({"id": key, "title": title, "items": [
        {"kind": "field", "name": field["name"]} for field in fields
    ]})


def make_contract(args):
    slug = args.project_id or project_id(args.title)
    if len(slug) > 64 or not PROJECT_ID.fullmatch(slug):
        raise ValueError("Project ID must be lowercase words separated by hyphens, up to 64 characters.")
    if not args.title.strip() or len(args.title) > 128:
        raise ValueError("Provide a title up to 128 characters.")
    if not args.terraform_only:
        if not GITHUB_REPO.fullmatch(args.repository.rstrip("/")):
            raise ValueError("Provide the HTTPS URL of the owning GitHub repository with --repository.")
        if not args.summary.strip() or len(args.summary) > 640:
            raise ValueError("Provide a summary up to 640 characters with --summary.")
    if (args.medallion or args.artifacts) and not args.aidp:
        raise ValueError("--medallion and --artifacts are AIDP options. Include --aidp.")
    modes = ["existing"] if args.existing_compartment_only else ["new", "existing"]
    contract = {
        "schema_version": 2, "execution_source": "oci_resource_manager", "project_id": slug,
        "terraform": {"path": "terraform", "package_oci_credentials": False},
        "capabilities": {
            "compartment_modes": modes, "default_compartment_name": slug,
            "region_selection": "subscribed_compatible",
            "regional_requirements": ["aidp"] if args.aidp else [],
        },
        "presentation": {
            "title": args.title.strip(), "summary": args.summary.strip(),
            "href": args.repository.rstrip("/"), "tags": [],
        },
        "form": {"groups": base_groups(modes), "fields": []},
        "run_steps": [{"key": key, "label": label} for key, label in STEPS],
        "outputs": ["target_compartment_ocid", "deployment_region"],
    }
    form = contract["form"]
    storage = {}
    resources = set()
    if args.aidp:
        add_group(form, "aidp_platform", "AI Data Platform Workbench", aidp_fields(slug))
        contract["outputs"].extend(["aidp_platform_ocid", "aidp_workspace"])
        resources.add("oci_ai_data_platform_ai_data_platform")
    if args.bucket:
        storage["storage"] = ("bucket_mode", "new_bucket_name", "existing_bucket_name")
        add_group(form, "storage", "Object Storage", bucket_fields("storage", storage["storage"], slug))
    if args.artifacts:
        storage["artifacts"] = ("artifacts_mode", "artifacts_bucket_name", "artifacts_existing_bucket_name")
        add_group(form, "artifacts", "Artifacts", bucket_fields("artifacts", storage["artifacts"], "oci_artifacts"))
    if args.medallion:
        fields = []
        for layer in LAYERS:
            storage[layer] = (f"{layer}_bucket_mode", f"{layer}_new_bucket_name", f"{layer}_existing_bucket_name")
            fields.extend(bucket_fields(layer, storage[layer], f"oci_{layer}"))
        add_group(form, "medallion", "Medallion Architecture", fields)
    if storage:
        resources.add("oci_objectstorage_bucket")
        contract["outputs"].append("bucket_names")
    contract["presentation"]["tags"] = expected_tags(contract, resources)
    return contract, storage


def render_variables(fields):
    blocks = []
    for field in fields:
        name = field["name"]
        default = json.dumps(field.get("default", ""))
        body = [f'variable "{name}" {{', "  type    = string", f"  default = {default}"]
        if "options" in field:
            condition = f'contains(["new", "existing"], var.{name})'
        else:
            regex = json.dumps(field["pattern"])
            condition = f'var.{name} == "" || can(regex({regex}, var.{name}))'
        body.extend([
            "", "  validation {", f"    condition     = {condition}",
            f'    error_message = "Invalid value for {field["label"]}."', "  }", "}",
        ])
        blocks.append("\n".join(body))
    return "\n\n".join(blocks) + "\n"


def bucket_configuration(storage):
    width = max(map(len, storage))
    return "\n".join(
        f"    {key:<{width}} = {{ mode = var.{mode_name}, new_name = var.{new}, existing_name = var.{existing} }}"
        for key, (mode_name, new, existing) in storage.items()
    )


def render_terraform(contract, storage, aidp):
    files = {"main.tf": (TEMPLATES / "base.tf").read_text(encoding="utf-8")}
    if contract["form"]["fields"]:
        files["variables.tf"] = render_variables(contract["form"]["fields"])
    if storage:
        template = (TEMPLATES / "storage.tf").read_text(encoding="utf-8")
        files["storage.tf"] = template.replace("@@BUCKETS@@", bucket_configuration(storage))
    if aidp:
        files["aidp.tf"] = (TEMPLATES / "aidp.tf").read_text(encoding="utf-8")
    return files


def verify_terraform_contract(target, contract, storage):
    variables, outputs = set(), set()
    for path in target.glob("*.tf"):
        source = path.read_text(encoding="utf-8-sig")
        variables.update(re.findall(r'^\s*variable\s+"([A-Za-z0-9_]+)"\s*{', source, re.M))
        outputs.update(re.findall(r'^\s*output\s+"([A-Za-z0-9_]+)"\s*{', source, re.M))
    required = {"region", "compartment_ocid"} | {field["name"] for field in contract["form"]["fields"]}
    if storage:
        required.add("objectstorage_namespace")
    missing = (required - variables) | (set(contract["outputs"]) - outputs)
    if missing:
        raise ValueError("Terraform is missing declarations for: " + ", ".join(sorted(missing)))


def init_project(args):
    contract, storage = make_contract(args)
    project = args.project.resolve(strict=True)
    if not project.is_dir():
        raise ValueError("The project path must be a directory.")
    target = project / "terraform"
    if target.is_symlink() or (target.exists() and getattr(target.lstat(), "st_reparse_tag", 0)):
        raise ValueError("Use a terraform directory within the project.")
    files = {}
    if args.manifest_only:
        verify_terraform_contract(target, contract, storage)
    else:
        target.mkdir(exist_ok=True)
        if any(target.iterdir()):
            raise ValueError("The terraform directory already has content. Use check to review it.")
        files.update(render_terraform(contract, storage, args.aidp))
    if not args.terraform_only:
        files["deploy-studio.json"] = json.dumps(contract, ensure_ascii=False, indent=2) + "\n"
    created = []
    try:
        for name, data in files.items():
            path = target / name
            with path.open("x", encoding="utf-8", newline="\n") as destination:
                created.append(path)
                destination.write(data)
    except OSError:
        for path in created:
            path.unlink()
        raise
    print(f"Created {target} ({len(files)} files).")


def group_signature(group):
    return (
        group["title"].casefold(),
        [
            (item["kind"], item["name"], item.get("label", "").casefold(),
             item.get("span", 1), item.get("options", []))
            for item in group["items"]
        ],
    )


def generated_wallet_differences(capabilities, groups, fields):
    if capabilities.get("existing_database_wallet") != "oci_generated":
        return []
    differences = []
    selector = fields.get("existing_autonomous_database_ocid", {})
    if (
        capabilities.get("database_profile") != "new_or_existing"
        or selector.get("type") != "select"
        or selector.get("required") is not True
        or selector.get("options_source") != "oci_available_autonomous_databases"
        or selector.get("visible_when") != {"field": "autonomous_database_mode", "equals": "existing"}
    ):
        differences.append("Use a required existing Autonomous Database selector from oci_available_autonomous_databases.")
    if any(item["kind"] == "control" and item["name"] == "database_wallet" for group in groups for item in group["items"]):
        differences.append("Remove the database_wallet upload for OCI-generated wallets.")
    for name in ("autonomous_database_admin_password", "autonomous_database_wallet_password"):
        field = fields.get(name, {})
        if field.get("type") != "password" or field.get("required") is not True or field.get("secret") is not True:
            differences.append(f"Declare {name} as a required secret password for OCI-generated wallets.")
    return differences


def database_profile_differences(fields):
    differences = []
    for field in fields.values():
        if field.get("transform") != "database_profile":
            continue
        options = field.get("options", [])
        values = [field.get("default"), *(option["value"] for option in options)]
        if any(isinstance(value, str) and value.endswith(":DW") for value in values) or any(
            "data warehouse" in option["label"].casefold() for option in options
        ):
            differences.append(f"Use Lakehouse and workload LH instead of Data Warehouse and DW in {field['name']}.")
        if any(isinstance(value, str) and value.startswith("23ai:") for value in values):
            differences.append(f"Use database version 26ai instead of 23ai in {field['name']}.")
    return differences


def apex_layout_differences(groups, fields):
    application = "select_ai_apex_app_id"
    schema_modes = {"select_ai_grant_schemas": "new", "existing_select_ai_grant_schemas": "existing"}
    schema_fields = schema_modes.keys() & fields.keys()
    if application not in fields or not schema_fields:
        return []
    items = next((group["items"] for group in groups if group["id"] == "apex_application"), [])
    first_row = items[:1 + len(schema_fields)]
    if (
        not first_row or first_row[0]["name"] != application
        or {item["name"] for item in first_row[1:]} != schema_fields
        or any(item["kind"] != "field" or item.get("span", 1) != 1 for item in first_row)
    ):
        return ["Place APEX application on the left and Schemas exposed to Select AI on the right in the first Oracle APEX row. Use span 1 for each."]
    if len(schema_fields) == 2 and any(
        fields[name].get("visible_when") != {"field": "autonomous_database_mode", "equals": mode}
        for name, mode in schema_modes.items()
    ):
        return ["Show only the schema selector for the active Autonomous Database mode in the Oracle APEX row."]
    return []


def check_project(args):
    target = args.project.resolve(strict=True) / "terraform"
    source = target / "deploy-studio.json"
    raw = source.read_text(encoding="utf-8-sig")
    manifest = json.loads(raw)
    check_backends(args.studio, raw)
    if manifest.get("schema_version") != 2 or manifest.get("execution_source") != "oci_resource_manager":
        raise ValueError("Expected a v2 OCI Resource Manager manifest.")
    if manifest.get("terraform", {}).get("package_oci_credentials") is not False:
        raise ValueError("Set package_oci_credentials explicitly to false.")
    if not any(target.glob("*.tf")):
        raise ValueError("Terraform root must contain an HCL file.")
    groups = manifest["form"]["groups"]
    fields = {field["name"]: field for field in manifest["form"].get("fields", [])}
    group_ids = [group["id"] for group in groups]
    capabilities = manifest["capabilities"]
    modes = capabilities["compartment_modes"]
    expected = base_groups(modes)
    differences = []
    if group_ids[0] != "credentials" or list(map(group_signature, groups[:2])) != list(map(group_signature, expected)):
        differences.append("Use OCI credentials followed by Services to deploy with standard controls.")
    if manifest["capabilities"].get("region_selection") != "subscribed_compatible":
        differences.append("Select the region from OCI config and subscribed compatible regions.")
    default_compartment = manifest["capabilities"].get("default_compartment_name")
    if "new" in modes and (not default_compartment or not PROJECT_ID.fullmatch(default_compartment)):
        differences.append("Set a lowercase hyphenated default compartment name.")
    if "aidp_platform" in group_ids and fields.get("aidp_mode", {}).get("options") != options(
        "Create new AIDP", "Use existing AIDP"
    ):
        differences.append("Use the standard AIDP new/existing mode.")
    differences.extend(generated_wallet_differences(capabilities, groups, fields))
    differences.extend(database_profile_differences(fields))
    differences.extend(apex_layout_differences(groups, fields))
    if args.check_presentation:
        differences.extend(presentation_differences(manifest, target))
    fixed_buckets = {f"{layer}_new_bucket_name": f"oci_{layer}" for layer in LAYERS}
    if "medallion" not in group_ids:
        fixed_buckets.clear()
    if "artifacts" in group_ids:
        fixed_buckets["artifacts_bucket_name"] = "oci_artifacts"
    if "new_bucket_name" in fields:
        fixed_buckets["new_bucket_name"] = manifest["project_id"]
    differences.extend(
        f"Expected {field} to default to {default}."
        for field, default in fixed_buckets.items() if fields.get(field, {}).get("default") != default
    )
    for difference in differences:
        print(f"- {difference}")
    if differences:
        raise ValueError("Project has deviations from the starter standard.")
    print(f"{manifest['project_id']}: standard blocks in order ({', '.join(group_ids)}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Create the Terraform root and Deploy Studio manifest")
    init.add_argument("project", type=Path, help="Existing project directory")
    init.add_argument("--title", required=True)
    init.add_argument("--summary", default="", help="Required for the Deploy Studio manifest")
    init.add_argument("--repository", default="", help="Owning GitHub repository HTTPS URL, required for the manifest")
    scope = init.add_mutually_exclusive_group()
    scope.add_argument("--terraform-only", action="store_true", help="Generate only Terraform files")
    scope.add_argument("--manifest-only", action="store_true", help="Add a manifest to a compatible Terraform root")
    init.add_argument("--project-id")
    init.add_argument("--bucket", action="store_true", help="General Object Storage bucket")
    init.add_argument("--aidp", action="store_true")
    init.add_argument("--medallion", action="store_true")
    init.add_argument("--artifacts", action="store_true")
    init.add_argument("--existing-compartment-only", action="store_true")
    init.set_defaults(run=init_project)
    check = commands.add_parser("check", help="Check an existing manifest without editing it")
    check.add_argument("project", type=Path)
    check.add_argument("--studio", type=Path, action="append", default=[],
                       help="Check a CloudTechNext backend checkout; repeat to compare revisions")
    check.add_argument("--check-presentation", action="store_true",
                       help="Check the summary and ordered OCI services in the project card")
    check.set_defaults(run=check_project)

    studio = commands.add_parser("verify-studio", help="Run the CloudTechNext tracking, release refresh and email regression checks")
    studio.add_argument("studio", type=Path)
    studio.set_defaults(run=verify_studio)

    release = commands.add_parser("verify-release", help="Check the first refreshed release and manifest served by a portal")
    release.add_argument("project_id")
    release.add_argument("--portal", required=True)
    release.add_argument("--ref", required=True)
    release.add_argument("--sha", required=True)
    release.set_defaults(run=verify_release)
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, ImportError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
