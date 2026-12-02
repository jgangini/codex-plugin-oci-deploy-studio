"""Translate a Deploy Studio v2 manifest into inputs for the direct runner."""

import base64
import io
import json
import re
import secrets
import zipfile

from direct_release import worktree_path

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
VARIABLE = re.compile(r'^\s*variable\s+"([A-Za-z_][A-Za-z0-9_]*)"\s*\{', re.M)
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

    def check_supported(self):
        manifest = self.manifest
        if "existing" not in manifest["capabilities"]["compartment_modes"]:
            raise ValueError("Direct execution requires a release supporting an existing compartment.")
        if (manifest["terraform"].get("package_oci_credentials", True)
                or manifest["form"].get("files")
                or manifest.get("post_apply", {}).get("file_inputs")
                or manifest["capabilities"].get("existing_database_wallet", "none") != "none"):
            raise ValueError("This release requires packaged credentials or file/wallet inputs.")
        self.check_fields()
        self.check_hooks()

    def check_fields(self):
        for name, field in self.fields.items():
            if (field.get("transform", "none") not in {"none", "database_profile"}
                    or field.get("multiple") or field["type"] not in {"text", "password", "select", "number", "boolean"}):
                raise ValueError(f"Unsupported field in direct execution: {name}")
            if field.get("secret") and name in self.declared:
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
             if key in {"name", "type", "label", "required", "options", "options_source",
                        "options_parent", "visible_when", "secret", "default"}
             and (key != "default" or not field.get("secret"))}
            for field in self.fields.values()
        ]

    def visible(self, name, values, chain=frozenset()):
        if name in chain or name not in self.fields:
            raise ValueError("Invalid field visibility dependency.")
        guard = self.fields[name].get("visible_when")
        if not guard:
            return True
        parent = guard["field"]
        return self.visible(parent, values, chain | {name}) and normalize(values.get(parent)) == guard["equals"]

    def inputs(self, supplied, read_secret, *, test_secrets=False):
        for name in supplied:
            if name not in self.fields or self.fields[name].get("secret"):
                raise ValueError("Public inputs contain an unknown or secret field.")
        effective = {name: field.get("default") for name, field in self.fields.items()}
        effective.update(supplied)
        public, private, variables = {}, {}, {}
        for name, field in self.fields.items():
            if not self.visible(name, effective):
                if name in supplied:
                    raise ValueError(f"Remove the inactive field: {name}")
                continue
            is_secret = field.get("secret")
            value = secret_value(field, effective, read_secret, test_secrets) if is_secret else effective[name]
            value = validate_value(field, value)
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


def secret_value(field, effective, read_secret, test_secrets):
    if not test_secrets:
        return read_secret(field["label"])
    guard = field.get("generate_password_when")
    if not field.get("generate_password") or (guard and normalize(effective.get(guard["field"])) != guard["equals"]):
        raise ValueError("The selected mode requires an existing secret. Use the protected prompt.")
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
    if field.get("options") and value not in {option["value"] for option in field["options"]}:
        raise ValueError(f"Select one of the declared options for {name}.")
    return value
