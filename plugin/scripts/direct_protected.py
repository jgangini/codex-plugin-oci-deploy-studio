"""Protected inputs for the Select AI Analyzer direct wallet contract."""

import base64
import binascii
import configparser
from contextlib import contextmanager
import hmac
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import zipfile


WALLET_VARIABLES = frozenset({"autonomous_database_admin_password", "autonomous_database_wallet_password"})
RUNTIME_FILES = {
    "runtime_oci_identity": ("DEPLOY_STUDIO_RUNTIME_OCI_IDENTITY", 8192),
    "runtime_oci_key": ("DEPLOY_STUDIO_RUNTIME_OCI_KEY", 16384),
}
MAX_WALLET = 1024 * 1024
MAX_PLAN_SECRETS = 16384
OPERATOR_PROFILE_FIELDS = ("user", "tenancy", "region", "fingerprint")
MAX_OPERATOR_FILE = 128_000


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


def private_bytes(path, maximum, *, allowed_mode=0o700):
    try:
        fd = os.open(Path(path).expanduser(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid()
                    or not metadata.st_mode & stat.S_IRUSR or stat.S_IMODE(metadata.st_mode) & ~allowed_mode):
                raise ValueError("Use regular files owned and readable only by the local executor.")
            data = stream.read(maximum + 1)
    except OSError:
        raise ValueError("Could not open a protected input file.") from None
    if not data or len(data) > maximum:
        raise ValueError("A protected input file is empty or exceeds its size limit.")
    return data


def unique_secret_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate protected field.")
    return fields


def read_plan_secrets(path):
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("Use a Linux executor for a protected PLAN secret file.")
    if not path.is_absolute():
        raise ValueError("Use an absolute path for the protected PLAN secret file.")
    payload = private_bytes(path, MAX_PLAN_SECRETS, allowed_mode=0o600)
    try:
        values = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_secret_fields)
    except (ValueError, RecursionError):
        raise ValueError("Expected a UTF-8 JSON object with unique protected field IDs.") from None
    if not isinstance(values, dict) or any(not isinstance(value, str) for value in values.values()):
        raise ValueError("Expected a JSON object with string values for protected fields.")
    try:
        for value in values.values():
            value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("A protected field contains an invalid Unicode value.") from None
    return values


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


@contextmanager
def staged_operator_config(config, key, profile):
    if not sys.platform.startswith("linux") or not hasattr(os, "O_NOFOLLOW"):
        raise ValueError("Use a Linux executor for uploaded OCI operator credentials.")
    if not config.is_absolute() or not key.is_absolute():
        raise ValueError("Use absolute paths for uploaded OCI operator credentials.")
    raw_config = private_bytes(config, MAX_OPERATOR_FILE, allowed_mode=0o600)
    raw_key = private_bytes(key, MAX_OPERATOR_FILE, allowed_mode=0o600)
    uploaded = configparser.ConfigParser(interpolation=None)
    try:
        uploaded.read_string(raw_config.decode("utf-8-sig"))
        selected = {field: uploaded[profile][field].strip() for field in OPERATOR_PROFILE_FIELDS}
    except (ValueError, configparser.Error, KeyError):
        raise ValueError("The uploaded OCI config must contain the selected API-key profile.") from None
    with tempfile.TemporaryDirectory(prefix="oci-studio-operator-") as temporary:
        folder = Path(temporary)
        key_path, config_path = folder / "key.pem", folder / "config"
        normalized = configparser.ConfigParser(interpolation=None)
        normalized["DEFAULT"] = {**selected, "key_file": str(key_path)}
        content = io.StringIO()
        normalized.write(content)
        stage_bytes(config_path, content.getvalue().encode())
        stage_bytes(key_path, raw_key)
        doctor = Path(__file__).resolve().parents[1] / "runtime/oci_credentials_doctor.py"
        validated = subprocess.run(
            [sys.executable, "-B", str(doctor), "--oci-dir", str(folder)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=15,
        )
        if validated.returncode:
            raise ValueError("The selected OCI profile and uploaded RSA PEM did not pass local validation.")
        yield config_path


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
