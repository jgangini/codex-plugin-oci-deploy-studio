"""Valida la correspondencia del config de OCI y su clave local sin usar la red."""

import argparse
import configparser
import hashlib
import re
import sys
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


MAX_FILE_BYTES = 128_000
REQUIRED_FIELDS = ("user", "tenancy", "region", "fingerprint")
REGION_PATTERN = r"(?:[a-z][a-z0-9]*-)+[1-9][0-9]*"
FINGERPRINT_PATTERN = r"(?:[0-9a-fA-F]{2}:){15}[0-9a-fA-F]{2}"


class CredentialValidationError(ValueError):
    """Error de diagnóstico que puede mostrarse sin revelar datos."""


def read_credentials_file(path: Path) -> bytes:
    try:
        if path.is_symlink() or not path.is_file():
            raise CredentialValidationError(f"{path.name} debe ser un archivo local.")
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise CredentialValidationError(f"No se pudo leer {path.name}.") from None
    if len(data) > MAX_FILE_BYTES:
        raise CredentialValidationError(f"{path.name} supera el límite de tamaño.")
    return data


def config_fingerprint(config: bytes, profile_name: str) -> str:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(config.decode("utf-8-sig"))
    except (UnicodeError, configparser.Error):
        raise CredentialValidationError("config debe ser un INI válido en UTF-8.") from None
    if profile_name not in parser:
        raise CredentialValidationError("El perfil solicitado no existe en config.")

    profile = parser[profile_name]
    missing = [field for field in REQUIRED_FIELDS if not profile.get(field, "").strip()]
    if missing:
        raise CredentialValidationError(f"Campos obligatorios sin valor en config ({', '.join(missing)}).")
    for kind in ("user", "tenancy"):
        if not re.fullmatch(rf"ocid1\.{kind}\.[a-z0-9]+\.[a-z0-9-]*\.[a-z0-9]+", profile[kind]):
            raise CredentialValidationError(f"El OCID de {kind} tiene un formato inválido.")
    if not re.fullmatch(REGION_PATTERN, profile["region"]):
        raise CredentialValidationError("El identificador de región tiene un formato inválido.")
    if not re.fullmatch(FINGERPRINT_PATTERN, profile["fingerprint"]):
        raise CredentialValidationError("El fingerprint de config tiene un formato inválido.")
    return profile["fingerprint"].lower()


def private_key_fingerprint(pem: bytes) -> str:
    try:
        key = serialization.load_pem_private_key(pem, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise CredentialValidationError("key.pem debe contener una clave privada RSA PEM sin cifrar.") from None
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise CredentialValidationError("key.pem debe contener una clave privada RSA de al menos 2048 bits.")
    public_key = key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    # OCI identifies the registered API key by this MD5 fingerprint.
    return hashlib.md5(public_key, usedforsecurity=False).digest().hex(":")


def validate_credentials(oci_dir: Path, profile_name: str = "DEFAULT") -> None:
    expected = config_fingerprint(read_credentials_file(oci_dir / "config"), profile_name)
    # The selected directory defines the key. Never dereference a path supplied in config.
    actual = private_key_fingerprint(read_credentials_file(oci_dir / "key.pem"))
    if actual != expected:
        raise CredentialValidationError("El fingerprint de config no coincide con key.pem.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oci-dir", type=Path, required=True, help="Carpeta que contiene config y key.pem.")
    parser.add_argument("--profile", default="DEFAULT", help="Perfil de config (predeterminado: DEFAULT).")
    args = parser.parse_args()
    try:
        validate_credentials(args.oci_dir, args.profile)
    except CredentialValidationError as error:
        print(error, file=sys.stderr)
        return 1
    print("Validación local correcta. No se consultó OCI.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
