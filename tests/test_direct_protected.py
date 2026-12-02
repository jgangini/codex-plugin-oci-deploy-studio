import base64
from contextlib import redirect_stdout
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
from oci_credentials_doctor import private_key_fingerprint
import studio_direct as direct


SYNTHETIC = {name: "Synthetic-" + name for name in protected.WALLET_VARIABLES}
SYNTHETIC["application_password"] = "Fixture-Application"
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

    def test_protected_plan_and_apply_pause_and_reuse_the_exact_plan(self):
        config = {"tenancy": "fixture", "region": "us-ashburn-1"}
        contract = self.contract()
        release = SimpleNamespace(root=self.root, url="fixture", tag="v0", sha="f" * 40)
        receipt_path = self.root / "receipt.json"
        args = SimpleNamespace(
            compartment="fixture", inputs=None, generate_test_secrets=False, timeout=1,
            receipt=receipt_path, prepare_release=False, approve_plan=None,
        )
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

    @unittest.skipUnless(os.environ.get("DEP78_PINNED_SOURCE"), "The exact PR source is optional.")
    def test_pinned_hook_verifies_dedicated_synthetic_identity(self):
        contract = Contract(Path(os.environ["DEP78_PINNED_SOURCE"]))
        contract.check_supported(allow_protected_wallet=True)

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
