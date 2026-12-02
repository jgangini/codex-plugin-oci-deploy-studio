"""Validate the project card against the services provisioned by its contract."""

import json
import re


MIN_SUMMARY_LENGTH = 40
MAX_SUMMARY_LENGTH = 640
SERVICE_ORDER = (
    "Container Registry",
    "Resource Manager",
    "Virtual Cloud Network",
    "Compute",
    "Object Storage",
    "Vault",
    "Autonomous AI Database",
    "OCI Functions",
    "Identity and Access Management (IAM)",
    "Logging",
    "Events",
    "Oracle APEX",
    "AI Data Platform Workbench",
)
SERVICE_PREFIXES = {
    "oci_artifacts_container_": "Container Registry",
    "oci_resourcemanager_": "Resource Manager",
    "oci_objectstorage_": "Object Storage",
    "oci_kms_": "Vault",
    "oci_vault_": "Vault",
    "oci_database_autonomous_": "Autonomous AI Database",
    "oci_functions_": "OCI Functions",
    "oci_identity_": "Identity and Access Management (IAM)",
    "oci_logging_": "Logging",
    "oci_events_": "Events",
    "oci_apex_": "Oracle APEX",
    "oci_ai_data_platform_": "AI Data Platform Workbench",
}
VCN_RESOURCES = {
    "oci_core_vcn", "oci_core_subnet", "oci_core_route_table",
    "oci_core_security_list", "oci_core_network_security_group",
    "oci_core_network_security_group_security_rule", "oci_core_service_gateway",
    "oci_core_internet_gateway", "oci_core_nat_gateway",
}
HCL_TOKENS = re.compile(
    r'(?P<quoted>"(?:[^"\\]|\\.)*")'
    r'|/\*[\s\S]*?\*/|//[^\r\n]*|\#[^\r\n]*'
    r'|<<-?[ \t]*(?P<marker>[A-Za-z_][\w-]*)[ \t]*\r?\n[\s\S]*?^[ \t]*(?P=marker)[ \t]*(?=\r?$)'
    r'|(?P<token>[A-Za-z_][\w-]*|[{}=])',
    re.MULTILINE,
)


def hcl_declarations(text):
    tokens = [match[0] for match in HCL_TOKENS.finditer(text) if match["quoted"] or match["token"]]
    depth = 0
    module = False
    for index, token in enumerate(tokens):
        if depth == 0 and token == "resource" and tokens[index + 3:index + 4] == ["{"]:
            yield "resource", tokens[index + 1].strip('"')
        if depth == 0 and token == "module" and tokens[index + 2:index + 3] == ["{"]:
            module = True
        if module and depth == 1 and tokens[index:index + 2] == ["source", "="]:
            yield "module", json.loads(tokens[index + 2])
        if token == "{":
            depth += 1
        if token == "}":
            depth -= 1
            if depth == 0:
                module = False


def terraform_declarations(target):
    for source in sorted(target.glob("*.tf")):
        yield from hcl_declarations(source.read_text(encoding="utf-8-sig"))
    for source in sorted(target.glob("*.tf.json")):
        data = json.loads(source.read_text(encoding="utf-8-sig"))
        yield from (("resource", name) for name in data.get("resource", {}))
        yield from (("module", module["source"]) for module in data.get("module", {}).values())


def managed_resource_types(target):
    root = target.resolve(strict=True)
    resources = set()
    seen = set()
    pending = [root]
    while pending:
        directory = pending.pop()
        if directory in seen:
            continue
        seen.add(directory)
        for kind, value in terraform_declarations(directory):
            if kind == "resource":
                if value.startswith("oci_"):
                    resources.add(value)
                continue
            if not isinstance(value, str) or not value.startswith(("./", "../")):
                raise ValueError("The presentation check requires local Terraform module sources.")
            path = (directory / value).resolve()
            if not path.is_relative_to(root) or not path.is_dir():
                raise ValueError(f"Terraform module must be inside the packaged root: {value}")
            pending.append(path)
    return resources


def expected_tags(manifest, resources):
    services = {"Resource Manager"}
    unknown = set()
    for name in resources - {"oci_identity_compartment"}:
        service = "Virtual Cloud Network" if name in VCN_RESOURCES else next(
            (label for prefix, label in SERVICE_PREFIXES.items() if name.startswith(prefix)), None
        )
        if name == "oci_core_instance":
            service = "Compute"
        if service:
            services.add(service)
        else:
            unknown.add(name)
    if unknown:
        raise ValueError("Add a presentation service mapping for managed OCI resources: " + ", ".join(sorted(unknown)))
    if (manifest.get("prepare") or {}).get("owned_container_repository") is True:
        services.add("Container Registry")
    include_paths = (manifest.get("post_apply") or {}).get("include_paths", [])
    if any(path == "apex" or path.startswith("apex/") for path in include_paths):
        services.add("Oracle APEX")
    return [service for service in SERVICE_ORDER if service in services]


def presentation_differences(manifest, target):
    presentation = manifest.get("presentation")
    if not isinstance(presentation, dict):
        yield "Define presentation with the project summary and service tags."
        return
    summary = presentation.get("summary")
    if (not isinstance(summary, str) or len(summary) > MAX_SUMMARY_LENGTH
            or len(" ".join(summary.split())) < MIN_SUMMARY_LENGTH):
        yield (f"Write presentation.summary in {MIN_SUMMARY_LENGTH} to {MAX_SUMMARY_LENGTH} characters. "
               "Describe what the project deploys and how to use it.")
    tags = expected_tags(manifest, managed_resource_types(target))
    if presentation.get("tags") != tags:
        yield "Set presentation.tags in this exact order: " + ", ".join(tags) + "."
