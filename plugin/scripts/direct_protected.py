"""Protected inputs for the Select AI Analyzer direct wallet contract."""

import base64
import binascii
import hmac
import io
import json
import os
from pathlib import Path
import stat
import zipfile


WALLET_VARIABLES = frozenset({"autonomous_database_admin_password", "autonomous_database_wallet_password"})
RUNTIME_FILES = {
    "runtime_oci_identity": ("DEPLOY_STUDIO_RUNTIME_OCI_IDENTITY", 8192),
    "runtime_oci_key": ("DEPLOY_STUDIO_RUNTIME_OCI_KEY", 16384),
}
MAX_WALLET = 1024 * 1024


def require_sensitive_variables(terraform):
    import hcl2
    from lark.exceptions import LarkError

    declarations = {}
    for path in sorted(terraform.glob("*.tf")) + sorted(terraform.glob("*.tf.json")):
        try:
            source = path.read_text(encoding="utf-8-sig")
            entries = ([json.loads(source).get("variable", {})] if path.suffix == ".json"
                       else hcl2.loads(source).get("variable", []))
        except (LarkError, ValueError):
            raise ValueError("Could not verify sensitive Terraform declarations.") from None
        for entry in entries:
            for name in WALLET_VARIABLES & entry.keys():
                if name in declarations:
                    raise ValueError("Duplicate protected Terraform variable.")
                declarations[name] = entry[name].get("sensitive") is True
    if declarations != dict.fromkeys(WALLET_VARIABLES, True):
        raise ValueError("The database and wallet passwords must be declared sensitive in Terraform.")


def private_bytes(path, maximum):
    try:
        fd = os.open(Path(path).expanduser(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
                raise ValueError("Use regular files owned and readable only by the local executor.")
            data = stream.read(maximum + 1)
    except OSError:
        raise ValueError("Could not open a protected input file.") from None
    if not data or len(data) > maximum:
        raise ValueError("A protected input file is empty or exceeds its size limit.")
    return data


def runtime_files(args):
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("Run the protected wallet flow on the Linux executor.")
    if any(not getattr(args, key) for key in RUNTIME_FILES):
        raise ValueError("Supply the dedicated runtime identity and signing key as protected local files.")
    return {environment: private_bytes(getattr(args, key), maximum)
            for key, (environment, maximum) in RUNTIME_FILES.items()}


def stage_bytes(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def require_matching_plan_secrets(plan, private):
    values = plan.get("variables", {})
    for key in WALLET_VARIABLES:
        planned = values.get(key, {}).get("value")
        if not isinstance(planned, str) or not hmac.compare_digest(planned.encode(), private[key].encode()):
            raise ValueError("The approved PLAN could not verify both protected Terraform inputs.")


def wallet_from_state(state):
    database_id = state.get("outputs", {}).get("autonomous_database_id", {}).get("value")
    matches = [instance["attributes"]
               for resource in state.get("resources", [])
               if not resource.get("module") and resource.get("mode") == "managed"
               and resource.get("type") == "oci_database_autonomous_database_wallet"
               and resource.get("name") == "adb_wallet"
               for instance in resource["instances"] if not instance.get("deposed")]
    if (not isinstance(database_id, str) or not database_id.startswith("ocid1.autonomousdatabase.")
            or len(matches) != 1 or matches[0].get("autonomous_database_id") != database_id):
        raise ValueError("The applied state has no unique wallet for its Autonomous Database.")
    encoded = matches[0].get("content")
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_WALLET + 2) // 3):
        raise ValueError("The generated wallet is missing or exceeds its size limit.")
    try:
        wallet = base64.b64decode(encoded, validate=True)
        with zipfile.ZipFile(io.BytesIO(wallet)) as archive:
            if len(wallet) > MAX_WALLET or archive.getinfo("tnsnames.ora").file_size == 0:
                raise ValueError("The generated wallet is incomplete.")
    except (binascii.Error, zipfile.BadZipFile, KeyError):
        raise ValueError("The generated wallet is invalid.") from None
    return wallet
