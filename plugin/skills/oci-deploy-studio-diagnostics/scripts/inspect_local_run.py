"""Find one Cloud Tech Next local capture without exposing its contents."""

import argparse
from datetime import datetime
import html
import json
from pathlib import Path
import re
import stat


RUN_ID = re.compile(r"dep_[0-9a-f]{16}")
REPLICA = re.compile(r"vps-cloudtechnext-[a-z0-9-]+")
TIMESTAMPED_CAPTURE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
MAX_MESSAGE_BYTES = 256 * 1024
MAX_LOG_BYTES = 2 * 1024 * 1024
MAX_LOG_HEAD_BYTES = 256 * 1024
JOB_FIELDS = {
    "project_id": r"[a-z0-9][a-z0-9-]{0,79}",
    "source_ref": r"v[0-9]+[.][0-9]+[.][0-9]+(?:[-+][A-Za-z0-9.+-]{1,40})?",
    "source_commit_sha": r"[0-9a-f]{40}",
    "region": r"[a-z]{2,4}(?:-[a-z0-9]+)+-[0-9]{1,2}",
    "status": r"queued|running|failed|succeeded|canceled|destroying|destroyed",
}
LOG_FILES = ("deployment.log", "resource-manager-failure-report.txt", "cloud-init-output.log")
MARKERS = {
    "vm_bootstrap_failed": r"application bootstrap failed or timed out",
    "cloud_init_scripts_user_failed": r"failed to run module scripts-user",
    "terraform_remote_exec_error": r"error:\s*remote-exec provisioner error",
    "deployment_queued": r"deployment queued for isolated OCI workspace",
    "oci_credentials_validated": r"OCI credentials validated with live tenant access",
    "resource_manager_stack_created": r"resource manager stack created from uploaded Terraform zip",
    "terraform_plan_started": r"resource manager deployment preparation started",
    "terraform_apply_started": r"resource manager apply job started",
    "terraform_apply_succeeded": r"resource manager apply job succeeded",
    "terraform_plan_succeeded": r"resource manager deployment preparation succeeded",
    "oci_quota_or_limit": r"\b(?:quotaexceeded|limitexceeded)\b",
    "oci_iam_policy_chain_limit": r"\bPolicyStatementsLimitPerCompartmentChainExceeded\b",
    "oci_capacity_unavailable": r"\bout of host capacity\b",
    "oci_not_authorized_or_not_found": r"\bnotauthorizedornotfound\b",
    "ssh_connected": r"remote-exec\):\s*connected!",
    "ssh_public_key_rejected": r"permission denied \(publickey\)",
    "ssh_host_key_verification_failed": r"host key verification failed",
    "application_login_verified": r"setup and application login verified",
    "demo_queries_verified": r"Select AI demo queries(?: and starter questions)? verified for",
    "starter_questions_verified": r"Select AI demo queries and starter questions verified for",
}
OBSERVED_STAGES = (
    "deployment_queued", "oci_credentials_validated", "resource_manager_stack_created",
    "terraform_plan_started", "terraform_plan_succeeded", "terraform_apply_started", "terraform_apply_succeeded",
    "application_login_verified", "demo_queries_verified", "starter_questions_verified",
)
DURATION_MARKERS = {
    "queued_to_credentials_validated": ("deployment_queued", "oci_credentials_validated"),
    "terraform_plan": ("terraform_plan_started", "terraform_plan_succeeded"),
    "terraform_apply": ("terraform_apply_started", "terraform_apply_succeeded"),
    "apply_to_application_login": ("terraform_apply_succeeded", "application_login_verified"),
}
TIMELINE_ROW = re.compile(r"([0-9T:.+Z-]+) \[(info|warning|success|error)\] (.*)")


def safe_type(path: Path, predicate) -> bool:
    """Require a regular file or directory and do not follow Windows junctions."""
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return False
    reparse_point = getattr(entry, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return not reparse_point and predicate(entry.st_mode)


def read_text(path: Path, limit: int, *, section: str = "all") -> str:
    if not safe_type(path, stat.S_ISREG):
        return ""
    with path.open("rb") as stream:
        if section == "tail" and path.stat().st_size > limit:
            stream.seek(-limit, 2)
        payload = stream.read(limit if section == "head" else limit + 1)
    if len(payload) > limit:
        return ""
    return payload.decode("utf-8-sig", errors="replace")


def capture_roots(studio: Path, replica: str | None):
    local = studio / ".local"
    if not safe_type(local, stat.S_ISDIR):
        return
    if replica is None:
        yield local
    for entry in [local / replica] if replica else sorted(local.iterdir()):
        if REPLICA.fullmatch(entry.name) and safe_type(entry, stat.S_ISDIR):
            emails = entry / "emails"
            if safe_type(emails, stat.S_ISDIR):
                yield emails


def read_capture(directory: Path, deployment_id: str) -> tuple[str, str, dict] | None:
    if not safe_type(directory, stat.S_ISDIR):
        return None
    try:
        message = json.loads(read_text(directory / "message.json", MAX_MESSAGE_BYTES))
    except ValueError:
        return None
    if not isinstance(message, dict):
        return None
    metadata = message.get("metadata")
    if isinstance(metadata, dict) and metadata.get("deployment_id") == deployment_id:
        if directory.name == deployment_id and metadata.get("kind") == "deployment_outputs":
            return "deployment_outputs", "", metadata
    if metadata:
        return None
    body = read_text(directory / "email.html", MAX_MESSAGE_BYTES)
    heading = "<h2>Deployment failed</h2>"
    identity = f"Deployment <strong>{deployment_id}</strong> for <strong>"
    if heading in body and identity in body:
        return "deployment_failure", html.unescape(re.sub(r"<[^>]+>", " ", body)), {}
    return None


def find_captures(studio: Path, deployment_id: str, replica: str | None):
    for root in capture_roots(studio, replica):
        expected = root / deployment_id
        for directory in (expected, *(entry for entry in sorted(root.iterdir()) if TIMESTAMPED_CAPTURE.fullmatch(entry.name))):
            capture = read_capture(directory, deployment_id)
            if capture:
                yield directory, *capture


def ssh_artifact_names(directory: Path, deployment_id: str) -> list[str]:
    legacy = re.compile(rf"cloudtechnext-[a-z0-9-]+-{deployment_id}-vm-ssh-key\.zip")
    known = {"ssh-private-key.pem", "vm-ssh-access.zip"}
    return sorted(
        entry.name for entry in directory.iterdir()
        if (entry.name in known or legacy.fullmatch(entry.name)) and safe_type(entry, stat.S_ISREG)
    )


def deployment_log_sections(log_head: str) -> tuple[dict, str]:
    header, separator, timeline = log_head.replace("\r\n", "\n").partition("\n\nTIMELINE\n")
    if not separator or not header.startswith("AI Cloud Tech Next deployment log\n"):
        return {}, ""
    fields = dict(line.split(": ", 1) for line in header.splitlines()[1:] if ": " in line)
    return fields, timeline


def captured_job(metadata: dict, log_info: dict, timeline_text: str) -> tuple[dict, list[dict], dict]:
    job = {}
    for source in (metadata, log_info):
        for field, pattern in JOB_FIELDS.items():
            value = source.get(field)
            if isinstance(value, str) and re.fullmatch(pattern, value):
                job[field] = value

    observed = {}
    timeline = []
    # Everything after the first blank line is native command output.
    for row in timeline_text.splitlines():
        if not row:
            break
        match = TIMELINE_ROW.fullmatch(row)
        if not match:
            continue
        try:
            at = datetime.fromisoformat(match[1])
        except ValueError:
            continue
        if at.tzinfo is None:
            continue
        for marker in OBSERVED_STAGES:
            if marker not in observed and re.search(MARKERS[marker], match[3], re.IGNORECASE):
                observed[marker] = at
                timeline.append({"event": marker, "timestamp": at.isoformat()})

    seconds = {
        phase: round((observed[end] - observed[start]).total_seconds(), 3)
        for phase, (start, end) in DURATION_MARKERS.items()
        if start in observed and end in observed and observed[end] >= observed[start]
    }
    return job, timeline, seconds


def replica_worker_setting(studio: Path, replica: str | None) -> dict:
    if not replica:
        return {}
    local = studio / ".local"
    directory = local / replica
    if not safe_type(local, stat.S_ISDIR) or not safe_type(directory, stat.S_ISDIR):
        return {"replica": replica}
    try:
        receipt = json.loads(read_text(directory / "receipt.json", MAX_MESSAGE_BYTES))
    except (ValueError, OSError):
        return {"replica": replica}
    if isinstance(receipt, dict) and receipt.get("project") == replica and isinstance(receipt.get("workers_enabled"), bool):
        return {"replica": replica, "worker_enabled_in_replica_receipt": receipt["workers_enabled"]}
    return {"replica": replica}


def inspect_run(studio: Path, deployment_id: str, replica: str | None = None) -> dict:
    captures = list(find_captures(studio, deployment_id, replica))
    result = {"deployment_id": deployment_id}
    if len(captures) != 1:
        return {
            **result,
            "status": "ambiguous" if captures else "not_found",
            "captures": [directory.relative_to(studio).as_posix() for directory, *_ in captures],
            **replica_worker_setting(studio, replica),
        }

    directory, kind, failure_text, metadata = captures[0]
    capture_replica = directory.parent.parent.name if directory.parent.name == "emails" else None
    log_head = read_text(directory / "deployment.log", MAX_LOG_HEAD_BYTES, section="head")
    log_info, timeline_text = deployment_log_sections(log_head)
    log_id = log_info.get("id")
    if log_id != deployment_id:
        log_info, timeline_text = {}, ""
    job, timeline, seconds = captured_job(metadata, log_info, timeline_text)
    logs = {
        name: read_text(directory / name, MAX_LOG_BYTES, section="tail")
        for name in LOG_FILES
        if (name != "deployment.log" or log_id in (None, deployment_id))
        and safe_type(directory / name, stat.S_ISREG)
    }
    if "deployment.log" in logs and log_head:
        logs["deployment.log"] = log_head + "\n" + logs["deployment.log"]
    if failure_text:
        logs["email.html"] = failure_text
    markers = {
        marker: [name for name, content in logs.items() if re.search(pattern, content, re.IGNORECASE)]
        for marker, pattern in MARKERS.items()
    }
    return {
        **result,
        "status": "found",
        "capture": directory.relative_to(studio).as_posix(),
        "kind": kind,
        **replica_worker_setting(studio, capture_replica),
        "job_at_capture": job,
        "timeline": timeline,
        "observed_durations_seconds": seconds,
        "evidence_files": list(logs),
        "markers": {marker: names for marker, names in markers.items() if names},
        "ssh_artifacts": ssh_artifact_names(directory, deployment_id),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio", type=Path, required=True, help="AI Cloud Tech Next checkout")
    parser.add_argument("--deployment", required=True, help="Exact Deploy Studio deployment ID")
    parser.add_argument("--replica", help="Limit the search to this local replica")
    args = parser.parse_args()
    if not RUN_ID.fullmatch(args.deployment):
        parser.error("Expected a deployment ID matching dep_[0-9a-f]{16}.")
    if args.replica and not REPLICA.fullmatch(args.replica):
        parser.error("Expected a local replica name beginning with vps-cloudtechnext-.")

    try:
        result = inspect_run(args.studio.resolve(), args.deployment, args.replica)
    except OSError as error:
        result = {"deployment_id": args.deployment, "status": "unreadable", "error": type(error).__name__}
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "found" else 1


if __name__ == "__main__":
    raise SystemExit(main())
