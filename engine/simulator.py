"""Offline Deploy Studio scenario using a pinned release and simulated OCI jobs."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from resource_jobs import (
    CreateApplyJobOperationDetails,
    CreateJobDetails,
    create_apply_job,
    create_plan_job,
)


PROJECT = "select-ai-analyzer"
REF = "v1.0.17"
COMMIT = "4f0238c48f1d8db2b3c3cf20f5b4dbc01c8d4828"
MANIFEST_DIGEST = "62ad81e80dfd7fb3ba9bd73f8dfbc43b2dd3757a5caa8aa1066fdaa819836956"
MANIFEST_FILE = Path(__file__).with_name("fixtures") / f"{PROJECT}-{REF}.json"
REQUEST_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
REQUIRED_FIELDS = {"request_id", "project_id", "source_ref", "source_commit_sha", "demos"}
PLAN_ADDRESSES = (
    "oci_database_autonomous_database.ora26ai",
    "oci_core_instance.linux_instance",
    "oci_objectstorage_bucket.bucket",
)


class RequestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def verified_release() -> dict:
    raw = MANIFEST_FILE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST_DIGEST:
        raise RuntimeError("Pinned release manifest failed its integrity check.")
    manifest = json.loads(raw)
    field = next(item for item in manifest["form"]["fields"] if item["name"] == "select_ai_grant_schemas")
    if (
        manifest["schema_version"] != 2
        or manifest["project_id"] != PROJECT
        or manifest["execution_source"] != "oci_resource_manager"
        or not field["multiple"]
        or not any(option["value"] == "SH_DEMO" for option in field["options"])
    ):
        raise RuntimeError("Pinned release does not declare the Sales History contract.")
    return {
        "repository": "https://github.com/jgangini/select-ai-analyzer",
        "project_id": PROJECT,
        "source_ref": REF,
        "source_commit_sha": COMMIT,
        "manifest_schema": 2,
        "manifest_sha256": MANIFEST_DIGEST,
        "manifest_path": "terraform/deploy-studio.json",
        "post_apply_entrypoint": manifest["post_apply"]["entrypoint"],
    }


def validated_request(request: dict) -> dict:
    if not REQUIRED_FIELDS <= request.keys() or request.keys() - REQUIRED_FIELDS - {"scenario"}:
        raise RequestError(400, "Provide the release, the demo selection and the request ID.")
    if not isinstance(request["request_id"], str) or not REQUEST_ID.fullmatch(request["request_id"]):
        raise RequestError(400, "Invalid request ID.")
    if (request["project_id"], request["source_ref"], request["source_commit_sha"]) != (PROJECT, REF, COMMIT):
        raise RequestError(422, "The project, tag and SHA must match the pinned pilot release.")
    if request["demos"] != ["SH_DEMO"]:
        raise RequestError(422, "The pilot requires Sales History as its only selected demo.")
    scenario = request.get("scenario", "success")
    if scenario not in ("success", "iam_quota_failure"):
        raise RequestError(422, "Unknown simulation scenario.")
    return {**request, "scenario": scenario}


class SimulatedResourceManager:
    """Recording adapter for the two CloudTechNext job constructors."""

    def __init__(self, approved_plan_id: str | None = None, scenario: str = "success"):
        self.approved_plan_id = approved_plan_id
        self.scenario = scenario

    def create_job(self, details: CreateJobDetails) -> SimpleNamespace:
        operation = details.operation
        if operation == "APPLY":
            settings = details.job_operation_details
            if (
                not isinstance(settings, CreateApplyJobOperationDetails)
                or settings.execution_plan_strategy != "FROM_PLAN_JOB_ID"
                or not self.approved_plan_id
                or settings.execution_plan_job_id != self.approved_plan_id
            ):
                raise RuntimeError("APPLY requires the exact approved PLAN.")
        elif operation != "PLAN":
            raise RuntimeError("Unsupported simulation operation.")
        failed = operation == "APPLY" and self.scenario == "iam_quota_failure"
        return SimpleNamespace(data=SimpleNamespace(
            id=f"sim-{operation.lower()}-{uuid4().hex}",
            lifecycle_state="FAILED" if failed else "SUCCEEDED",
            details=details,
        ))


class DeploymentStore:
    def __init__(self, path: str):
        self.path = path
        self.release = verified_release()
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS deployments (id TEXT PRIMARY KEY, request TEXT NOT NULL, result TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def get(self, deployment_id: str) -> dict:
        with closing(self.connect()) as connection:
            return self._read(connection, deployment_id)[1]

    def create(self, submitted: dict) -> dict:
        request = validated_request(submitted)
        deployment_id = request["request_id"]
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = self._read(connection, deployment_id, missing_ok=True)
            if existing is not None:
                if existing[0] != request:
                    raise RequestError(409, "This request ID already belongs to different inputs.")
                return existing[1]
            stack_id = f"sim-stack-{uuid4().hex}"
            plan = create_plan_job(SimulatedResourceManager(), stack_id, deployment_id)
            result = {
                "mode": "simulation",
                "provider": "simulated_resource_manager",
                "oci_api_calls": 0,
                "deployment_id": deployment_id,
                **self.release,
                "demos": request["demos"],
                "status": "waiting_for_approval",
                "stack_id": stack_id,
                "plan_job_id": plan.id,
                "plan": {
                    "operation": plan.details.operation,
                    "lifecycle_state": plan.lifecycle_state,
                    "resources": [{"address": address, "action": "create"} for address in PLAN_ADDRESSES],
                },
            }
            connection.execute("INSERT INTO deployments VALUES (?, ?, ?)", (
                deployment_id, json.dumps(request), json.dumps(result),
            ))
            return result

    def approve(self, deployment_id: str, approval: dict) -> dict:
        if approval.keys() != {"plan_job_id", "decision"} or approval["decision"] != "approve_simulation":
            raise RequestError(400, "Submit an explicit simulation approval and the plan job ID.")
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            request, result = self._read(connection, deployment_id)
            if approval["plan_job_id"] != result["plan_job_id"]:
                raise RequestError(409, "Approval does not match the stored PLAN.")
            if result["status"] != "waiting_for_approval":
                return result
            plan_id = result["plan_job_id"]
            client = SimulatedResourceManager(plan_id, request["scenario"])
            apply = create_apply_job(client, result["stack_id"], plan_id, deployment_id)
            result.update({
                "status": "succeeded" if apply.lifecycle_state == "SUCCEEDED" else "failed",
                "approval": approval,
                "apply_job_id": apply.id,
                "apply": {
                    "operation": apply.details.operation,
                    "lifecycle_state": apply.lifecycle_state,
                    "execution_plan_strategy": apply.details.job_operation_details.execution_plan_strategy,
                    "execution_plan_job_id": apply.details.job_operation_details.execution_plan_job_id,
                },
            })
            if apply.lifecycle_state == "SUCCEEDED":
                result["functional_evidence"] = {
                    "status": "pending_live_validation",
                    "demo": "SH_DEMO",
                    "language": "es",
                    "checks": ["Inicio de sesión", "Preguntas iniciales en español", "Consulta de ventas"],
                }
            else:
                result["apply"]["failure_code"] = "PolicyStatementsLimitPerCompartmentChainExceeded"
                result["apply"]["resources_created"] = [PLAN_ADDRESSES[0]]
                result["functional_evidence"] = {"status": "not_started"}
            connection.execute("UPDATE deployments SET result = ? WHERE id = ?", (
                json.dumps(result), deployment_id,
            ))
            return result

    @staticmethod
    def _read(connection, deployment_id: str, *, missing_ok: bool = False):
        row = connection.execute(
            "SELECT request, result FROM deployments WHERE id = ?", (deployment_id,)
        ).fetchone()
        if row is not None:
            return json.loads(row[0]), json.loads(row[1])
        if not missing_ok:
            raise RequestError(404, "Deployment not found.")
        return None
