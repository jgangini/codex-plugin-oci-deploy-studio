"""Resource Manager job construction from CloudTechNext 8d784ddb.

CloudTechNext functions below are retained verbatim. The simulation provides
structural equivalents of the OCI SDK model constructors and a recording client.
"""

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Protocol


@dataclass(frozen=True)
class CreateJobDetails:
    stack_id: str
    display_name: str
    operation: str
    job_operation_details: Any
    freeform_tags: dict[str, str]


@dataclass(frozen=True)
class CreatePlanJobOperationDetails:
    pass


@dataclass(frozen=True)
class CreateApplyJobOperationDetails:
    execution_plan_strategy: str
    execution_plan_job_id: str


class ResourceManagerClient(Protocol):
    def create_job(self, details: CreateJobDetails) -> Any: ...


rm_models = SimpleNamespace(
    CreateJobDetails=CreateJobDetails,
    CreateApplyJobOperationDetails=CreateApplyJobOperationDetails,
    CreatePlanJobOperationDetails=CreatePlanJobOperationDetails,
)


def _job_tags(deployment_id: str) -> dict[str, str]:
    return {"project": "cloudtechnext-launchpad", "deployment": deployment_id}


def _create_job(client: ResourceManagerClient, stack_id: str, deployment_id: str, operation: str, operation_details: Any) -> Any:
    details = rm_models.CreateJobDetails(
        stack_id=stack_id,
        display_name=f"ctn-{operation.lower()}-{deployment_id[-8:]}",
        operation=operation,
        job_operation_details=operation_details,
        freeform_tags=_job_tags(deployment_id),
    )
    return client.create_job(details).data


def create_plan_job(client: ResourceManagerClient, stack_id: str, deployment_id: str) -> Any:
    return _create_job(client, stack_id, deployment_id, "PLAN", rm_models.CreatePlanJobOperationDetails())


def create_apply_job(client: ResourceManagerClient, stack_id: str, plan_job_id: str, deployment_id: str) -> Any:
    return _create_job(
        client,
        stack_id,
        deployment_id,
        "APPLY",
        rm_models.CreateApplyJobOperationDetails(
            execution_plan_strategy="FROM_PLAN_JOB_ID",
            execution_plan_job_id=plan_job_id,
        ),
    )
