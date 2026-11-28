import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from oci_credentials_doctor import MAX_FILE_BYTES, CredentialValidationError, validate_credentials


class CredentialDoctorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = cls.key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        cls.fingerprint = hashlib.md5(public_key, usedforsecurity=False).digest().hex(":")

    def setUp(self):
        temp_root = Path(os.environ.get("OCI_DEPLOY_STUDIO_TEST_TMP") or tempfile.gettempdir())
        self.oci_dir = temp_root / f"oci-doctor-test-{uuid4().hex}"
        self.oci_dir.mkdir()
        self.addCleanup(self.oci_dir.rmdir)
        self.config = self.oci_dir / "config"
        self.pem = self.oci_dir / "key.pem"
        self.addCleanup(self.config.unlink, missing_ok=True)
        self.addCleanup(self.pem.unlink, missing_ok=True)
        self.write_config()
        self.pem.write_bytes(self.serialize(self.key))

    @staticmethod
    def serialize(key, pem_format=serialization.PrivateFormat.PKCS8):
        return key.private_bytes(
            serialization.Encoding.PEM,
            pem_format,
            serialization.NoEncryption(),
        )

    def write_config(self, profile="DEFAULT", **changes):
        settings = {
            "user": "ocid1.user.oc1..syntheticuserid",
            "tenancy": "ocid1.tenancy.oc1..synthetictenancyid",
            "region": "us-ashburn-1",
            "fingerprint": self.fingerprint.upper(),
            "key_file": "C:/synthetic/path-that-does-not-exist.pem",
            **changes,
        }
        lines = [f"[{profile}]", *(f"{key}={value}" for key, value in settings.items())]
        self.config.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    def test_matches_pkcs8_and_pkcs1_without_using_config_key_file(self):
        validate_credentials(self.oci_dir)
        self.pem.write_bytes(self.serialize(self.key, serialization.PrivateFormat.TraditionalOpenSSL))
        validate_credentials(self.oci_dir)

    def test_named_profile_must_exist_and_can_be_selected(self):
        self.write_config(profile="LAB")
        validate_credentials(self.oci_dir, "LAB")
        with self.assertRaisesRegex(CredentialValidationError, "perfil solicitado"):
            validate_credentials(self.oci_dir, "AUSENTE")

    def test_rejects_incomplete_or_malformed_config(self):
        for changes, message in [
            ({"region": ""}, "sin valor en config.*region"),
            ({"user": "ocid1.tenancy.oc1..synthetictype"}, "OCID de user"),
            ({"region": "https://invalid.example"}, "identificador de región"),
            ({"fingerprint": "00:00"}, "fingerprint de config"),
        ]:
            with self.subTest(changes=changes):
                self.write_config(**changes)
                with self.assertRaisesRegex(CredentialValidationError, message):
                    validate_credentials(self.oci_dir)

    def test_rejects_mismatched_key(self):
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.pem.write_bytes(self.serialize(other_key))
        with self.assertRaisesRegex(CredentialValidationError, "no coincide"):
            validate_credentials(self.oci_dir)

    def test_rejects_oversized_credential_files(self):
        self.pem.write_bytes(b"x" * (MAX_FILE_BYTES + 1))
        with self.assertRaisesRegex(CredentialValidationError, "key.pem supera el límite"):
            validate_credentials(self.oci_dir)

    def test_rejects_malformed_non_rsa_and_encrypted_keys(self):
        encrypted = self.key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(b"synthetic-password"),
        )
        for contents, message in [
            (b"-----BEGIN PRIVATE KEY-----\nmalformed\n-----END PRIVATE KEY-----", "sin cifrar"),
            (self.serialize(ec.generate_private_key(ec.SECP256R1())), "RSA de al menos"),
            (encrypted, "sin cifrar"),
        ]:
            with self.subTest(message=message):
                self.pem.write_bytes(contents)
                with self.assertRaisesRegex(CredentialValidationError, message):
                    validate_credentials(self.oci_dir)

    def test_cli_hides_config_contents_and_local_paths(self):
        doctor = Path(__file__).with_name("oci_credentials_doctor.py")
        command = [sys.executable, "-X", "utf8", str(doctor), "--oci-dir", str(self.oci_dir)]
        success = subprocess.run(command, capture_output=True, encoding="utf-8", check=False)
        self.assertEqual(success.returncode, 0)
        self.assertEqual(success.stdout.strip(), "Validación local correcta. No se consultó OCI.")
        self.assertEqual(success.stderr, "")
        self.config.write_text("not an INI: synthetic-confidential-value\n", encoding="utf-8")
        failure = subprocess.run(command, capture_output=True, encoding="utf-8", check=False)
        self.assertEqual(failure.returncode, 1)
        self.assertEqual(failure.stderr.strip(), "config debe ser un INI válido en UTF-8.")
        self.assertEqual(failure.stdout, "")


if __name__ == "__main__":
    unittest.main()
