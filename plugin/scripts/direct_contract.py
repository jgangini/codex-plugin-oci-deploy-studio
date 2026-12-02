"""Translate a Deploy Studio v2 manifest into inputs for the direct runner."""

import base64
import io
import json
import re
import secrets
import zipfile

from direct_release import worktree_path
from direct_protected import RUNTIME_FILES, WALLET_VARIABLES, require_sensitive_variables

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
VARIABLE = re.compile(r'^\s*variable\s+"([A-Za-z_][A-Za-z0-9_]*)"\s*\{', re.M)
PUBLIC_CONTROLS = {"oci_config", "oci_key", "oci_region", "existing_compartment"}
PUBLIC_FIELD_PROPERTIES = {
    "name", "type", "label", "required", "options", "options_source", "options_parent", "multiple",
    "visible_when", "secret", "default", "min_length", "max_length", "pattern", "transform",
}
OCI_INPUTS = {
    "tenancy_ocid", "compartment_ocid", "region", "objectstorage_namespace",
    "deployment_suffix", "source_commit_sha",
}


class Contract:
    def __init__(self, root):
        self.manifest = json.loads((root / "terraform" / "deploy-studio.json").read_text(encoding="utf-8"))
        self.root = root
        manifest = self.manifest
        if manifest.get("schema_version") != 2 or manifest.get("execution_source") != "oci_resource_manager":
            raise ValueError("Direct deployment requires a v2 OCI Resource Manager manifest.")
        self.project = manifest["project_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", self.project):
            raise ValueError("Invalid project ID.")
        terraform = manifest["terraform"]
        self.terraform = worktree_path(root, terraform["path"])
        self.fields = {field["name"]: field for field in manifest["form"]["fields"]}
        if len(self.fields) != len(manifest["form"]["fields"]) or any(
            not NAME.fullmatch(name) or name in OCI_INPUTS for name in self.fields
        ):
            raise ValueError("Invalid or duplicate manifest field name.")
        self.declared = {
            name for path in self.terraform.glob("*.tf")
            for name in VARIABLE.findall(path.read_text(encoding="utf-8-sig"))
        }
        for path in self.terraform.glob("*.tf.json"):
            self.declared.update(json.loads(path.read_text(encoding="utf-8-sig")).get("variable", {}))
        if not self.declared:
            raise ValueError("Terraform root does not declare input variables.")

    @property
    def protected_wallet(self):
        return (self.project == "select-ai-analyzer"
                and self.manifest["capabilities"].get("existing_database_wallet") == "oci_generated")

    def check_supported(self, *, allow_protected_wallet=False):
        manifest = self.manifest
        if "existing" not in manifest["capabilities"]["compartment_modes"]:
            raise ValueError("Direct execution requires a release supporting an existing compartment.")
        if manifest["terraform"].get("package_oci_credentials", True) or self.hook("post_apply").get("file_inputs"):
            raise ValueError("This release requires packaged credentials or file/wallet inputs.")
        if self.protected_wallet:
            if not allow_protected_wallet:
                raise ValueError("Review Resource Manager access and pass --allow-resource-manager-secrets.")
            self.check_protected_wallet()
        elif manifest["form"].get("files") or manifest["capabilities"].get("existing_database_wallet", "none") != "none":
            raise ValueError("This release requires unsupported file/wallet inputs.")
        self.check_fields()
        self.check_hooks()

    def check_protected_wallet(self):
        fields = self.manifest["form"].get("files", [])
        actual = {field["name"]: (field.get("environment"), field.get("max_bytes"), field.get("required"))
                  for field in fields}
        expected = {name: (environment, maximum, True) for name, (environment, maximum) in RUNTIME_FILES.items()}
        if (len(fields) != len(expected) or actual != expected
                or not self.hook("post_apply").get("requires_oci_credentials")
                or self.hook("preflight").get("secret_inputs")
                or "autonomous_database_id" not in self.manifest["outputs"]
                or (self.manifest.get("email") or {}).get("attachments")):
            raise ValueError("Unsupported protected runtime or wallet contract.")
        secret_variables = {name for name, field in self.fields.items() if field.get("secret") and name in self.declared}
        if (secret_variables != WALLET_VARIABLES
                or any(not self.fields[name].get("required") or self.fields[name].get("visible_when")
                       or self.fields[name].get("transform", "none") != "none" for name in WALLET_VARIABLES)):
            raise ValueError("Unexpected protected Terraform variables.")
        if not WALLET_VARIABLES.issubset(self.hook("post_apply").get("secret_inputs", [])):
            raise ValueError("The post-apply hook must declare the protected database inputs.")
        require_sensitive_variables(self.terraform)

    def check_reference_plan(self):
        manifest = self.manifest
        if (not self.protected_wallet or "existing" not in manifest["capabilities"]["compartment_modes"]
                or manifest["terraform"].get("package_oci_credentials", True)
                or manifest["form"].get("files") or self.hook("preflight") or self.hook("prepare")):
            raise ValueError("The reviewed reference PLAN requires a wallet manifest with no credential packaging or PLAN hooks.")
        declared_secrets = {name for name in self.declared & self.fields.keys() if self.fields[name].get("secret")}
        if declared_secrets != WALLET_VARIABLES:
            raise ValueError("Unexpected Terraform secrets for the reviewed reference PLAN.")
        self.check_fields()
        require_sensitive_variables(self.terraform)

    def check_fields(self):
        for name, field in self.fields.items():
            supported_multi = (self.protected_wallet and name == "select_ai_grant_schemas"
                               and field["type"] == "select" and field.get("options") and not field.get("secret"))
            if (field.get("transform", "none") not in {"none", "database_profile"}
                    or (field.get("multiple") and not supported_multi)
                    or field["type"] not in {"text", "password", "select", "number", "boolean"}):
                raise ValueError(f"Unsupported field in direct execution: {name}")
            if field.get("secret") and name in self.declared and not (self.protected_wallet and name in WALLET_VARIABLES):
                raise ValueError(f"Direct execution does not send secret Terraform variable {name} to the stack.")

    def check_hooks(self):
        prepare_outputs = self.hook("prepare").get("output_variables", {})
        preflight_outputs = set(self.hook("preflight").get("output_inputs", []))
        if set(prepare_outputs) & (OCI_INPUTS | self.fields.keys() | preflight_outputs):
            raise ValueError("Prepare outputs overlap with other inputs.")
        if (set(prepare_outputs) | preflight_outputs) - self.declared:
            raise ValueError("Hook outputs must be declared Terraform variables.")
        for hook in ("preflight", "prepare", "post_apply"):
            declared = self.hook(hook)
            if declared and not self.entrypoint(hook).is_file():
                raise ValueError(f"Release is missing the {hook} script.")
            for name in declared.get("secret_inputs", []):
                if not self.fields.get(name, {}).get("secret"):
                    raise ValueError(f"{hook} requests an undeclared secret.")

    def hook(self, name):
        return self.manifest.get(name) or {}

    def entrypoint(self, name):
        return worktree_path(self.root, self.hook(name)["entrypoint"])

    def options(self):
        return [
            {key: value for key, value in field.items()
             if key in {"name", "type", "label", "required", "options", "options_source", "multiple",
                        "options_parent", "visible_when", "secret", "default"}
             and (key != "default" or not field.get("secret"))}
            for field in self.fields.values()
        ]

    def public_form(self, *, reference_plan=False):
        form = self.manifest["form"]
        files = [] if reference_plan else form.get("files", [])
        public_fields = {name: field for name, field in self.fields.items()
                         if not (reference_plan and field.get("secret"))}
        allowed_items = {
            "field": public_fields.keys(), "file": {file["name"] for file in files}, "control": PUBLIC_CONTROLS,
        }
        fields = []
        for field in public_fields.values():
            allowed = PUBLIC_FIELD_PROPERTIES - {"default", "options"} if field.get("secret") else PUBLIC_FIELD_PROPERTIES
            fields.append({key: value for key, value in field.items() if key in allowed})
        return {
            "fields": fields,
            "files": [{key: value for key, value in file.items()
                       if key in {"name", "label", "required", "accept", "max_bytes", "visible_when"}}
                      for file in files],
            "groups": [
                {"id": group["id"], "title": group["title"], "items": [
                    {key: value for key, value in item.items() if key in {"kind", "name", "label", "span"}}
                    for item in group.get("items", []) if item["name"] in allowed_items.get(item["kind"], ())
                ]}
                for group in form.get("groups", [])
            ],
        }

    def visible(self, name, values, chain=frozenset()):
        if name in chain or name not in self.fields:
            raise ValueError("Invalid field visibility dependency.")
        guard = self.fields[name].get("visible_when")
        if not guard:
            return True
        parent = guard["field"]
        return self.visible(parent, values, chain | {name}) and normalize(values.get(parent)) == guard["equals"]

    def require_active_secret_fields(self, effective, supplied):
        active = {name for name, field in self.fields.items() if field.get("secret") and self.visible(name, effective)}
        if set(supplied) != active:
            raise ValueError("The protected PLAN file must contain exactly the active secret fields.")

    def inputs(self, supplied, read_secret, *, test_secrets=False, secret_values=None):
        for name in supplied:
            if name not in self.fields or self.fields[name].get("secret"):
                raise ValueError("Public inputs contain an unknown or secret field.")
        effective = {name: field.get("default") for name, field in self.fields.items()}
        effective.update(supplied)
        if secret_values is not None:
            self.require_active_secret_fields(effective, secret_values)
        public, private, variables = {}, {}, {}
        for name, field in self.fields.items():
            if not self.visible(name, effective):
                if name in supplied:
                    raise ValueError(f"Remove the inactive field: {name}")
                continue
            is_secret = field.get("secret")
            value = (secret_value(field, effective, read_secret, test_secrets, secret_values)
                     if is_secret else validate_value(field, effective[name]))
            if value is None:
                continue
            if is_secret:
                private[name] = value
                continue
            public[name] = value
            project_values = terraform_values(field, value)
            variables.update({key: val for key, val in project_values.items() if key in self.declared})
        return public, private, variables

    def archive(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(self.terraform.rglob("*")):
                if not path.is_file():
                    continue
                relative = path.relative_to(self.terraform)
                if (set(relative.parts) & {".terraform", ".git", ".oci", ".oci-deploy-studio", "deploy-studio.json"}
                        or ".tfstate" in path.name or ".tfvars" in path.name
                        or path.suffix.lower() in {".pem", ".key"}):
                    continue
                archive.write(path, relative.as_posix())
        return base64.b64encode(buffer.getvalue()).decode("ascii")


def normalize(raw):
    if isinstance(raw, bool):
        return str(raw).lower()
    return str(raw) if raw is not None else ""


def secret_value(field, effective, read_secret, test_secrets, secret_values=None):
    if secret_values is not None:
        try:
            return validate_value(field, secret_values[field["name"]])
        except ValueError:
            raise ValueError("An active protected field has an invalid value.") from None
    if not test_secrets:
        return validate_value(field, read_secret(field["label"]))
    guard = field.get("generate_password_when")
    if not field.get("generate_password") or (guard and normalize(effective.get(guard["field"])) != guard["equals"]):
        raise ValueError("The selected mode requires an existing secret. Use the protected prompt.")
    return validate_value(field, synthetic_secret())


def synthetic_secret():
    return f"Aa1#{secrets.token_hex(8)}"


def terraform_values(field, value):
    name = field["name"]
    if field.get("transform") != "database_profile":
        return {name: value}
    version, separator, workload = value.partition(":")
    if not (version and separator and workload):
        raise ValueError(f"Invalid database profile: {name}")
    return {name: version, "autonomous_database_workload": workload}


def validate_value(field, raw):
    name = field["name"]
    if not (raw is None or isinstance(raw, (str, bool, int, float))):
        raise ValueError(f"Use a scalar value for {name}.")
    value = normalize(raw)
    if not value:
        if field.get("required"):
            raise ValueError(f"Missing required field: {name}")
        return None
    if field["type"] == "boolean" and value not in {"true", "false"}:
        raise ValueError(f"Use true or false for {name}.")
    if field["type"] == "number":
        float(value)
    if not (field.get("min_length", 0) <= len(value) <= field.get("max_length", 16384)):
        raise ValueError(f"Invalid length for {name}.")
    if field.get("pattern") and not re.fullmatch(field["pattern"], value):
        raise ValueError(f"Invalid format for {name}.")
    if field.get("options"):
        selected = value.split(",") if field.get("multiple") else [value]
        if (len(selected) != len(set(selected))
                or set(selected) - {option["value"] for option in field["options"]}):
            raise ValueError(f"Select valid options for {name}.")
    return value
