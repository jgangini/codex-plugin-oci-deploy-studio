import base64
import configparser
from contextlib import nullcontext, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin/scripts"))
sys.path.insert(0, str(ROOT / "plugin/runtime"))
import direct_protected as protected
from direct_contract import Contract
from direct_release import REFERENCE_REPOSITORY, REFERENCE_SHA, REFERENCE_TAG
from oci_credentials_doctor import private_key_fingerprint
import studio_direct as direct


SYNTHETIC = {name: "Synthetic-" + name for name in protected.WALLET_VARIABLES}
DEVELOPER_PASSWORD = "autonomous_database_developer_password"
SYNTHETIC[DEVELOPER_PASSWORD] = "Fixture-Application"
DATABASE = "ocid1.autonomousdatabase.oc1.iad.demo"


def wallet_state(database=DATABASE):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("tnsnames.ora", "demo")
    return {"outputs": {"autonomous_database_id": {"value": DATABASE}}, "resources": [
        {"mode": "managed", "type": "oci_database_autonomous_database_wallet", "name": "adb_wallet",
         "instances": [{"attributes": {"autonomous_database_id": database,
                                       "content": base64.b64encode(data.getvalue()).decode()}}]},
    ]}


def response(value):
    return SimpleNamespace(data=json.dumps(value).encode())


class ProtectedContractTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        tf = self.root / "terraform"
        tf.mkdir()
        self.manifest = {
            "schema_version": 2, "execution_source": "oci_resource_manager", "project_id": "select-ai-analyzer",
            "terraform": {"path": "terraform", "package_oci_credentials": False},
            "capabilities": {"compartment_modes": ["existing"], "existing_database_wallet": "oci_generated"},
            "form": {
                "fields": [{"name": name, "label": name, "type": "password", "secret": True, "required": True}
                           for name in SYNTHETIC],
                "files": [{"name": name, "environment": env, "max_bytes": size, "required": True}
                          for name, (env, size) in protected.RUNTIME_FILES.items()],
            },
            "post_apply": {"entrypoint": "post.py", "requires_oci_credentials": True, "secret_inputs": list(SYNTHETIC)},
            "outputs": ["autonomous_database_id"], "email": {"attachments": []},
        }
        self.variables = tf / "variables.tf"
        self.variables.write_text("\n".join(
            f'variable "{name}" {{\n  type = string\n  sensitive = true\n}}'
            for name in protected.WALLET_VARIABLES
        ), encoding="utf-8")
        (self.root / "post.py").write_text("", encoding="utf-8")

    def contract(self):
        (self.root / "terraform/deploy-studio.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        return Contract(self.root)

    def test_public_form_is_versioned_and_excludes_secret_defaults_and_file_bindings(self):
        field = self.manifest["form"]["fields"][0]
        field["default"] = "hidden-default"
        field["options"] = [{"label": "Hidden", "value": "hidden-option"}]
        self.manifest["form"]["groups"] = [{"id": "operator", "title": "Operator", "items": [
            {"kind": "control", "name": "new_compartment"}, {"kind": "control", "name": "oci_config"},
        ]}]
        contract = self.contract()
        release = SimpleNamespace(root=self.root, url="https://github.com/example/fixture", tag="v1", sha="f" * 40)
        args = direct.parser().parse_args(["inspect", release.url, release.tag, "--form-json"])
        with (patch.object(direct, "source_scratch", side_effect=TemporaryDirectory),
              patch.object(direct, "Release", return_value=release),
              redirect_stdout(io.StringIO()) as output):
            direct.main(args)
        result = json.loads(output.getvalue())
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["commit_sha"], release.sha)
        self.assertEqual(result["form"]["groups"][0]["items"], [{"kind": "control", "name": "oci_config"}])
        self.assertEqual({field["name"] for field in result["form"]["fields"]}, set(SYNTHETIC))
        for private_value in ("hidden-default", "hidden-option", "runtime_oci_identity_path", '"environment"'):
            self.assertNotIn(private_value, output.getvalue())

    def test_opt_in_requires_sensitive_variables_and_no_attachments(self):
        with self.assertRaisesRegex(ValueError, "--allow-resource-manager-secrets"):
            self.contract().check_supported()
        self.contract().check_supported(allow_protected_wallet=True)
        self.manifest["email"]["attachments"] = ["adb_wallet.zip"]
        with self.assertRaisesRegex(ValueError, "Unsupported protected"):
            self.contract().check_supported(allow_protected_wallet=True)
        self.manifest["email"]["attachments"] = []
        text = self.variables.read_text(encoding="utf-8").replace("sensitive = true", "# sensitive = true", 1)
        self.variables.write_text(text, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "declared sensitive"):
            self.contract().check_supported(allow_protected_wallet=True)

    def test_wallet_matches_the_database_and_is_a_zip(self):
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(protected.wallet_from_state(wallet_state()))))
        with self.assertRaisesRegex(ValueError, "no unique wallet"):
            protected.wallet_from_state(wallet_state("ocid1.autonomousdatabase.oc1.iad.wrong"))
        bad = wallet_state()
        bad["resources"][0]["instances"][0]["attributes"]["content"] = "bad-base64"
        with self.assertRaisesRegex(ValueError, "invalid"):
            protected.wallet_from_state(bad)

    def test_selects_only_declared_demo_schemas(self):
        self.manifest["form"]["fields"].append({
            "name": "select_ai_grant_schemas", "label": "Schemas", "type": "select", "multiple": True,
            "options": [{"value": "SH_DEMO"}, {"value": "FLEXCUBE_DEMO"}],
        })
        contract = self.contract()
        contract.check_supported(allow_protected_wallet=True)
        options = {"select_ai_grant_schemas": "SH_DEMO,FLEXCUBE_DEMO"}
        self.assertEqual(contract.inputs(options, SYNTHETIC.__getitem__)[0], options)
        for invalid in ("SH_DEMO,UNKNOWN", "SH_DEMO,SH_DEMO"):
            with self.assertRaisesRegex(ValueError, "Select valid options"):
                contract.inputs({"select_ai_grant_schemas": invalid}, SYNTHETIC.__getitem__)

    def test_protected_plan_accepts_only_active_field_ids(self):
        self.manifest["form"]["fields"].extend([
            {"name": "enabled", "label": "Enabled", "type": "boolean", "default": False},
            {"name": "extra_password", "label": "Another label", "type": "password", "secret": True,
             "visible_when": {"field": "enabled", "equals": "true"}, "required": True},
        ])
        contract = self.contract()
        prompt = Mock(side_effect=AssertionError("The prompt must not be used."))
        public, private, variables = contract.inputs({}, prompt, secret_values=SYNTHETIC)
        self.assertEqual(public, {"enabled": "false"})
        self.assertEqual(private, SYNTHETIC)
        self.assertEqual(variables, {})
        missing = {name: value for name, value in SYNTHETIC.items() if name != DEVELOPER_PASSWORD}
        for invalid in (missing, {**SYNTHETIC, "extra_password": "inactive"}, {**SYNTHETIC, "enabled": "false"}):
            with self.assertRaisesRegex(ValueError, "exactly the active secret fields"):
                contract.inputs({}, prompt, secret_values=invalid)
        with self.assertRaisesRegex(ValueError, "invalid value"):
            contract.inputs({}, prompt, secret_values={**SYNTHETIC, DEVELOPER_PASSWORD: ""})
        prompt.assert_not_called()

    def test_protected_file_is_plan_only_and_requires_opt_in(self):
        common = ["plan", "project", "tag", "--trust-source", "f" * 40, "--compartment", "test"]
        cli = direct.parser()
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.parse_args([*common, "--secrets-file", "/private/example.json", "--generate-test-secrets"])
            with self.assertRaises(SystemExit):
                cli.parse_args(["apply", "--approve-plan", "example", "--receipt", "receipt.json",
                                "--secrets-file", "/private/example.json"])
        args = cli.parse_args([*common, "--secrets-file", "/private/example.json"])
        with patch.object(direct, "compartment") as lookup, self.assertRaisesRegex(ValueError, "requires an opted-in"):
            direct.plan(args, None, self.contract(), self.root, {})
        lookup.assert_not_called()

    def test_plan_resources_uses_bounded_public_metadata_only(self):
        valid = {"type": "oci_core_instance", "name": "select-ai", "address": "secret-address", "index": "secret-index",
                 "change": {"actions": ["delete", "create"], "before": "secret-before", "after": "secret-after"}}
        invalid = [dict(valid, name="invalid name"), dict(valid, change={"actions": {"create": "secret"}}),
                   dict(valid, change={"actions": ["no-op"]}), dict(valid, change={"actions": ["not-allowed"]})]
        self.assertEqual(direct.plan_resources({"resource_changes": [*invalid, valid]}), [
            {"type": "oci_core_instance", "name": "select-ai", "actions": ["delete", "create"]},
        ])
        self.assertEqual(len(direct.plan_resources({"resource_changes": [valid] * 101})), 100)

    def test_protected_plan_and_apply_pause_and_reuse_the_exact_plan(self):
        config = {"tenancy": "fixture", "region": "us-ashburn-1"}
        contract = self.contract()
        release = SimpleNamespace(root=self.root, url="fixture", tag="v0", sha="f" * 40)
        receipt_path = self.root / "receipt.json"
        args = SimpleNamespace(
            compartment="fixture", inputs=None, generate_test_secrets=False, timeout=1,
            receipt=receipt_path, prepare_release=False, approve_plan=None, allow_resource_manager_secrets=True,
            secrets_file=None,
        )
        if os.name == "posix":
            args.secrets_file = self.root / "secrets.json"
            protected.stage_bytes(args.secrets_file, json.dumps(SYNTHETIC).encode())
        client = Mock()
        client.create_stack.return_value.data.id = "stack-fixture"
        planned = SimpleNamespace(id="plan-fixture", stack_id="stack-fixture", operation="PLAN",
                                  lifecycle_state="SUCCEEDED", time_created=1)
        applied = SimpleNamespace(id="apply-fixture", operation="APPLY", lifecycle_state="SUCCEEDED")
        client.create_job.side_effect = [SimpleNamespace(data=planned), SimpleNamespace(data=applied)]
        client.get_job.side_effect = lambda identity: SimpleNamespace(data=planned if identity == planned.id else applied)
        data = {"format_version": "1.2", "variables": {
            name: {"value": SYNTHETIC[name]} for name in protected.WALLET_VARIABLES
        }}
        client.get_job_tf_plan.return_value = response(data)
        client.get_job_tf_state.return_value = response(wallet_state())
        files = {"DEPLOY_STUDIO_RUNTIME_OCI_KEY": b"fixture-key"}
        log = io.StringIO()
        with (patch.object(direct, "compartment", return_value={"id": "compartment", "name": "fixture"}),
              patch.object(direct.oci.object_storage, "ObjectStorageClient"),
              patch.object(direct.oci.resource_manager, "ResourceManagerClient", return_value=client),
              patch.object(direct, "runtime_files", side_effect=lambda _: files.copy()),
              patch.object(direct, "run_hook", return_value={}) as hook,
              patch.object(direct, "prompt_secret", side_effect=SYNTHETIC.__getitem__) as prompt,
              patch.object(direct, "Release", return_value=release),
              patch.object(direct, "stack_jobs", return_value=[planned]),
              patch.object(direct, "source_scratch", side_effect=TemporaryDirectory), redirect_stdout(log)):
            direct.plan(args, release, contract, self.root, config)
            if args.secrets_file:
                prompt.assert_not_called()
            stack = client.create_stack.call_args.args[0]
            self.assertEqual(stack.freeform_tags["catalog_item"], contract.project)
            self.assertEqual(stack.variables, {name: SYNTHETIC[name] for name in protected.WALLET_VARIABLES})
            self.assertEqual(client.create_job.call_args.args[0].operation, "PLAN")
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            client.get_job_tf_state.assert_not_called()
            with self.assertRaisesRegex(ValueError, "exact non-test PLAN"):
                direct.apply(args, receipt, config, client)
            args.approve_plan = planned.id
            with self.assertRaisesRegex(ValueError, "exact non-test PLAN"):
                direct.apply(args, {**receipt, "test_secrets": True}, config, client)
            prompt.side_effect = lambda _: "Wrong-password"
            with self.assertRaisesRegex(ValueError, "could not verify"):
                direct.apply(args, receipt, config, client)
            self.assertEqual(client.create_job.call_count, 1)
            self.assertFalse(receipt_path.with_name("receipt.json.apply").exists())
            prompt.side_effect = SYNTHETIC.__getitem__
            direct.apply(args, receipt, config, client)
        apply_request = client.create_job.call_args.args[0].job_operation_details
        self.assertEqual(apply_request.execution_plan_strategy, "FROM_PLAN_JOB_ID")
        self.assertEqual(apply_request.execution_plan_job_id, planned.id)
        client.get_job_tf_state.assert_called_once_with(applied.id)
        self.assertEqual(hook.call_args.args[-1], SYNTHETIC)
        self.assertIn("DEPLOY_STUDIO_ADB_WALLET", hook.call_args.kwargs["protected_files"])
        persisted = log.getvalue() + receipt_path.read_text(encoding="utf-8")
        for value in SYNTHETIC.values():
            self.assertNotIn(value, persisted)


@unittest.skipUnless(os.name == "posix", "The hardened hook uses Linux file protections.")
class ProtectedFilesTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    @unittest.skipUnless(sys.platform.startswith("linux"), "The uploaded profile is staged on Linux.")
    def test_uploaded_operator_uses_only_selected_key_and_cleans_staging(self):
        pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        )
        conf, key = self.root / "config", self.root / "key.pem"
        profile = ("[LAB]\nuser=ocid1.user.oc1..demooperator\ntenancy=ocid1.tenancy.oc1..demotenancy\n"
                   f"region=us-ashburn-1\nfingerprint={private_key_fingerprint(pem)}\n"
                   "key_file=/disallowed/host/path.pem\nsecurity_token_file=/disallowed/token\n")
        protected.stage_bytes(conf, profile.encode())
        protected.stage_bytes(key, pem)
        args = direct.parser().parse_args(["inventory", "--compartments-json", "--config", str(conf),
                                          "--operator-key", str(key), "--profile", "LAB"])
        with direct.operator_credentials(args) as settings:
            staged_key = Path(settings["key_file"])
            staged_config = staged_key.with_name("config")
            self.assertEqual(staged_key.read_bytes(), pem)
            self.assertEqual(staged_key.stat().st_mode & 0o777, 0o600)
            self.assertEqual(staged_config.stat().st_mode & 0o777, 0o600)
            parsed = configparser.ConfigParser()
            parsed.read(staged_config)
            self.assertNotIn("security_token_file", parsed["DEFAULT"])
            self.assertEqual(settings["region"], "us-ashburn-1")
        self.assertFalse(staged_key.parent.exists())
        self.assertTrue(key.exists())
        conf.write_text(profile.replace(private_key_fingerprint(pem), ":".join(["00"] * 16)), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "did not pass local validation"):
            with direct.operator_credentials(args):
                self.fail("mismatched credentials were accepted")

    def test_input_rejects_shared_files_and_symlinks(self):
        path = self.root / "key.pem"
        protected.stage_bytes(path, b"fixture")
        self.assertEqual(protected.private_bytes(path, 10), b"fixture")
        link = self.root / "link"
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            protected.private_bytes(link, 10)
        path.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "readable only"):
            protected.private_bytes(path, 10)

    def test_plan_secret_file_permissions_size_and_encoding(self):
        path = self.root / "secrets.json"
        protected.stage_bytes(path, json.dumps(SYNTHETIC).encode())
        self.assertEqual(protected.read_plan_secrets(path), SYNTHETIC)
        path.chmod(0o400)
        self.assertEqual(protected.read_plan_secrets(path), SYNTHETIC)
        for mode in (0o644, 0o700):
            path.chmod(mode)
            with self.assertRaisesRegex(ValueError, "readable only"):
                protected.read_plan_secrets(path)
        path.chmod(0o200)
        with self.assertRaises(ValueError):
            protected.read_plan_secrets(path)
        path.chmod(0o600)
        link = self.root / "secrets-link"
        link.symlink_to(path)
        with self.assertRaisesRegex(ValueError, "Could not open"):
            protected.read_plan_secrets(link)
        with self.assertRaisesRegex(ValueError, "absolute path"):
            protected.read_plan_secrets(Path("secrets.json"))
        for raw in (b'{"example":"a","example":"b"}', b'{"example":null}', b'{"example":"\\ud800"}',
                    b'{"example":"' + b'a' * 16384 + b'"}'):
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                protected.read_plan_secrets(path)

    @unittest.skipUnless(os.environ.get("DEP78_PINNED_SOURCE"), "The exact PR source is optional.")
    def test_pinned_hook_verifies_dedicated_synthetic_identity(self):
        contract = Contract(Path(os.environ["DEP78_PINNED_SOURCE"]))
        contract.check_supported(allow_protected_wallet=True)
        self.assertEqual({field["name"] for field in contract.public_form()["fields"] if field.get("secret")}, set(SYNTHETIC))

        def key():
            return rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
            )

        operator, runtime = key(), key()
        path = self.root / "operator.pem"
        protected.stage_bytes(path, operator)
        tenancy = "ocid1.tenancy.oc1..demotenancy"
        config = {"tenancy": tenancy, "region": "us-ashburn-1", "user": "ocid1.user.oc1..demooperator",
                  "fingerprint": private_key_fingerprint(operator), "key_file": str(path)}
        identity = {"tenancy": tenancy, "user": "ocid1.user.oc1..demoruntime",
                    "fingerprint": private_key_fingerprint(runtime)}
        files = {"DEPLOY_STUDIO_RUNTIME_OCI_IDENTITY": json.dumps(identity).encode(),
                 "DEPLOY_STUDIO_RUNTIME_OCI_KEY": runtime}
        direct.run_hook(contract, None, self.root, config, "post_apply", {}, {},
                        protected_files=files, verify_runtime=True)
        identity["user"] = config["user"]
        files["DEPLOY_STUDIO_RUNTIME_OCI_IDENTITY"] = json.dumps(identity).encode()
        with self.assertRaisesRegex(ValueError, "Protected runtime preflight failed"):
            direct.run_hook(contract, None, self.root, config, "post_apply", {}, {},
                            protected_files=files, verify_runtime=True)


@unittest.skipUnless(os.environ.get("DEP78_REFERENCE_SOURCE"), "The published reference source is optional.")
class AnalyzerReferencePlanTest(unittest.TestCase):
    def test_reference_plan_only_signs_oci_requests_and_uses_disposable_database_inputs(self):
        source = Path(os.environ["DEP78_REFERENCE_SOURCE"])
        release = SimpleNamespace(root=source, url=REFERENCE_REPOSITORY, tag=REFERENCE_TAG, sha=REFERENCE_SHA)
        config = {"tenancy": "tenant-fixture", "region": "us-ashburn-1", "key_file": "/fixture/operator-only.pem"}
        client = Mock()
        client.create_stack.return_value.data.id = "fake-stack"
        job = SimpleNamespace(id="fake-plan", stack_id="fake-stack", operation="PLAN", lifecycle_state="SUCCEEDED")
        client.create_job.return_value.data = job
        client.get_job.return_value.data = job
        client.get_job_tf_plan.return_value = response({"format_version": "1.2", "variables": {}})
        with TemporaryDirectory() as directory:
            receipt_path = Path(directory) / "receipt.json"
            public_path = Path(directory) / "public.json"
            public_path.write_text(json.dumps({"autonomous_database_mode": "existing",
                                               "existing_autonomous_database_ocid": DATABASE}), encoding="utf-8")
            args = direct.parser().parse_args(["plan", release.url, release.tag, "--trust-source", release.sha,
                                              "--reference-plan", "--operator-key", "/fixture/key.pem",
                                              "--compartment", "Lab", "--receipt", str(receipt_path),
                                              "--inputs", str(public_path)])
            inspect = direct.parser().parse_args(["inspect", release.url, release.tag, "--form-json"])
            with (patch.object(direct, "source_scratch", side_effect=TemporaryDirectory),
                  patch.object(direct, "Release", return_value=release),
                  patch.object(direct, "operator_credentials", return_value=nullcontext(config)),
                  patch.object(direct, "compartment", return_value={"id": "dest", "name": "Lab"}),
                  patch.object(direct, "prompt_secret") as prompt,
                  patch.object(direct, "runtime_files") as runtime,
                  patch.object(direct, "run_hook") as hook,
                  patch.object(direct.oci.object_storage, "ObjectStorageClient") as storage,
                  patch.object(direct.oci.resource_manager, "ResourceManagerClient", return_value=client) as rm,
                  redirect_stdout(io.StringIO()) as output):
                storage.return_value.get_namespace.return_value.data = "namespace-fixture"
                direct.main(inspect)
                direct.main(args)
                prompt.assert_not_called()
                runtime.assert_not_called()
                hook.assert_not_called()
                rm.assert_called_once_with(config)
            records = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertTrue(records[0]["plan"]["reference_plan_only"])
            self.assertFalse(records[0]["form"]["files"])
            self.assertFalse(any(field.get("secret") for field in records[0]["form"]["fields"]))
            self.assertTrue(records[-1]["plan_only"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.assertTrue(receipt["plan_only"])
            self.assertEqual(receipt["plan_job"], job.id)
            client.create_job.assert_called_once()
            self.assertEqual(client.create_job.call_args.args[0].operation, "PLAN")
            stack = client.create_stack.call_args.args[0]
            self.assertEqual(stack.freeform_tags[direct.PLAN_ONLY_TAG], "true")
            self.assertEqual(stack.variables["source_commit_sha"], REFERENCE_SHA)
            self.assertEqual(stack.variables["source_ref"], REFERENCE_TAG)
            self.assertNotIn(DEVELOPER_PASSWORD, stack.variables)
            for field in protected.WALLET_VARIABLES:
                self.assertRegex(stack.variables[field], "^Aa1#[0-9a-f]{16}$")
                self.assertNotIn(stack.variables[field], output.getvalue())
                self.assertNotIn(stack.variables[field], receipt_path.read_text(encoding="utf-8"))
            self.assertNotIn(config["key_file"], str(stack.variables))
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(stack.config_source.zip_file_base64_encoded))) as archive:
                self.assertFalse(any(name.endswith(".pem") for name in archive.namelist()))
            with self.assertRaisesRegex(ValueError, "restricted to PLAN"):
                direct.approved_plan(SimpleNamespace(approve_plan=job.id), receipt, client)

    def test_reference_wrong_release_and_remote_apply_are_rejected(self):
        source = Path(os.environ["DEP78_REFERENCE_SOURCE"])
        release = SimpleNamespace(root=source, url=REFERENCE_REPOSITORY, tag="v1.0.18", sha="f" * 40)
        args = direct.parser().parse_args(["plan", release.url, release.tag, "--trust-source", release.sha,
                                          "--reference-plan", "--compartment", "Lab", "--operator-key", "/tmp/key.pem"])
        with (patch.object(direct, "source_scratch", side_effect=TemporaryDirectory),
              patch.object(direct, "Release", return_value=release),
              patch.object(direct, "operator_credentials") as credentials):
            with self.assertRaisesRegex(ValueError, "reviewed Select AI Analyzer v1.0.17"):
                direct.main(args)
            credentials.assert_not_called()
        config = {"tenancy": "fixture", "region": "us-ashburn-1"}
        receipt = {**config, "stack": "fixture", "compartment": {"id": "dest"}, "tags": {}}
        with patch.object(direct.oci.resource_manager, "ResourceManagerClient") as rm:
            rm.return_value.get_stack.return_value.data = SimpleNamespace(
                compartment_id="dest", freeform_tags={direct.PLAN_ONLY_TAG: "true"},
            )
            with self.assertRaisesRegex(ValueError, "restricted to PLAN"):
                direct.checked_stack(config, receipt, applying=True)
            rm.return_value.create_job.assert_not_called()
