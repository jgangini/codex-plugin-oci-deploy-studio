"""Compare trusted CloudTechNext revisions and run deployment regression checks."""

import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


BACKEND_VALIDATOR = """
import contextlib
import io
import json
import re
import sys

with contextlib.redirect_stdout(io.StringIO()):
    from app.services.deployment_source import DeploymentManifest

    try:
        DeploymentManifest.model_validate_json(sys.stdin.read())
    except ValueError as exc:
        issues = exc.errors(include_url=False, include_context=False, include_input=False)
    else:
        issues = []

def safe_field(part):
    if isinstance(part, int) or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,79}", str(part)):
        return str(part)
    return "<field>"

print(json.dumps([
    (".".join(map(safe_field, issue["loc"])) or "<manifest>", safe_field(issue["type"]))
    for issue in issues[:20]
]))
"""


def check_backends(checkouts: list[Path], manifest: str) -> None:
    failed = False
    for checkout in checkouts:
        root = checkout.resolve()
        backend = root / "app" / "backend"
        if not (backend / "app" / "services" / "deployment_source.py").is_file():
            print(f"{root}: CloudTechNext backend validator not found.")
            failed = True
            continue
        try:
            result = subprocess.run(
                [sys.executable, "-B", "-c", BACKEND_VALIDATOR],
                cwd=backend, input=manifest, encoding="utf-8", capture_output=True, timeout=30,
            )
            if result.returncode:
                raise ValueError("Backend process failed")
            issues = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            print(f"{root}: could not run the backend validator with {sys.executable}.")
            failed = True
            continue
        if issues:
            print(f"{root}: deployment manifest rejected.")
            for field, kind in issues:
                print(f"  {field}: {kind}")
            failed = True
        else:
            print(f"{root}: Deploy Studio backend contract: valid.")
    if failed:
        raise ValueError("The manifest must pass in every selected CloudTechNext checkout.")


def verify_studio(args) -> None:
    root = args.studio.resolve(strict=True)
    frontend = root / "app" / "frontend"
    compose_file = root / "docker" / "docker-compose.dev.yml"
    checks = [
        ("Run tracking and release refresh", frontend, frontend / "scripts/check-project-switch.mjs",
         ["node", "scripts/check-project-switch.mjs"]),
        ("Deploy Studio resource tracking", frontend, frontend / "scripts/check-deployment-stages.mjs",
         ["node", "scripts/check-deployment-stages.mjs"]),
        ("Destroy job tracking", frontend, frontend / "scripts/check-jobs-refresh.mjs",
         ["node", "scripts/check-jobs-refresh.mjs"]),
        ("Terraform execution and synthetic deployment email", root, compose_file, [
            "docker", "compose", "--project-directory", ".", "-f", "docker/docker-compose.dev.yml",
            "run", "--rm", "--no-deps", "backend-test", "python", "-m", "pytest",
            "-p", "no:cacheprovider", "-q", "tests/test_terraform_execution.py",
            "tests/test_email_zip.py", "tests/test_email_artifacts.py",
        ]),
    ]
    failed = []
    for label, cwd, entry, command in checks:
        print(f"[{label}]", flush=True)
        if not entry.is_file():
            print(f"Check entry point not found: {entry}")
            failed.append(label)
            continue
        try:
            result = subprocess.run(command, cwd=cwd, check=False)
        except OSError:
            print(f"Could not start {command[0]}.")
            failed.append(label)
            continue
        if result.returncode:
            failed.append(label)
    if failed:
        raise ValueError("CloudTechNext checks failed: " + ", ".join(failed))
    print("CloudTechNext Terraform execution, portal tracking, release refresh and email checks passed.")


def portal_origin(value: str) -> str:
    parts = urlsplit(value)
    local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        (parts.scheme != "https" and not (parts.scheme == "http" and local))
        or not parts.hostname
        or parts.username is not None
        or parts.path not in {"", "/"}
        or parts.query or parts.fragment
    ):
        raise ValueError("Use an HTTPS portal origin or an HTTP loopback origin without credentials.")
    return f"{parts.scheme}://{parts.netloc}"


def fetch_json(origin: str, path: str) -> dict:
    limit = 2 * 1024 * 1024
    request = Request(f"{origin}{path}", headers={"Accept": "application/json", "Cache-Control": "no-cache"})
    try:
        with urlopen(request, timeout=30) as response:
            body = response.read(limit + 1)
    except HTTPError as exc:
        raise ValueError(f"The portal returned HTTP {exc.code} for {path}.") from None
    except (URLError, TimeoutError):
        raise ValueError(f"Could not reach the portal for {path}.") from None
    if len(body) > limit:
        raise ValueError(f"The portal response is too large for {path}.")
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError(f"The portal did not return a JSON object for {path}.")
    return data


def verify_release(args) -> None:
    origin = portal_origin(args.portal)
    if not re.fullmatch(r"[0-9a-f]{40}", args.sha):
        raise ValueError("Expected the full 40-character release commit SHA.")
    if not re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", args.ref):
        raise ValueError("Expected an exact stable release tag such as v1.0.0.")
    project = quote(args.project_id, safe="")
    items = fetch_json(origin, f"/api/deployment-releases/{project}?refresh=true").get("items")
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        raise ValueError("The refreshed catalog did not return a first release option.")
    first = items[0]
    if first.get("tag_name") != args.ref or first.get("commit_sha") != args.sha:
        raise ValueError("The first refreshed release differs from the expected tag or SHA.")
    manifest_response = fetch_json(
        origin, f"/api/deployment-manifests/{project}?{urlencode({'source_ref': args.ref})}",
    )
    manifest = manifest_response.get("manifest")
    if (
        manifest_response.get("ref") != args.ref or manifest_response.get("commit_sha") != args.sha
        or not isinstance(manifest, dict) or manifest.get("project_id") != args.project_id
        or manifest.get("schema_version") != 2
    ):
        raise ValueError("The portal manifest differs from the expected project, tag, SHA or schema version.")
    print(f"{origin}: {args.project_id} first release and manifest match {args.ref} at {args.sha}.")
