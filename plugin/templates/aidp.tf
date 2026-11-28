resource "oci_ai_data_platform_ai_data_platform" "deployment" {
  count = var.aidp_mode == "new" ? 1 : 0

  compartment_id         = var.compartment_ocid
  display_name           = var.aidp_display_name
  default_workspace_name = "${var.aidp_display_name}_workspace"
  ai_data_platform_type  = "STRUCTURED"

  lifecycle {
    precondition {
      condition     = var.aidp_display_name != ""
      error_message = "Provide a name for the new AIDP platform."
    }
  }

  timeouts {
    create = "120m"
  }
}

data "oci_ai_data_platform_ai_data_platform" "existing" {
  count = var.aidp_mode == "existing" ? 1 : 0

  ai_data_platform_id = var.existing_ai_data_platform_ocid

  lifecycle {
    precondition {
      condition     = var.existing_ai_data_platform_ocid != "" && var.existing_workspace_key != ""
      error_message = "Select the existing AIDP platform and workspace."
    }

    postcondition {
      condition     = self.compartment_id == var.compartment_ocid && self.state == "ACTIVE" && self.ai_data_platform_type == "STRUCTURED"
      error_message = "Select an active structured AIDP platform in the target compartment."
    }
  }
}

output "aidp_platform_ocid" {
  value = var.aidp_mode == "new" ? oci_ai_data_platform_ai_data_platform.deployment[0].id : data.oci_ai_data_platform_ai_data_platform.existing[0].id
}

output "aidp_workspace" {
  value = {
    name = var.aidp_mode == "new" ? oci_ai_data_platform_ai_data_platform.deployment[0].default_workspace_name : null
    key  = var.aidp_mode == "existing" ? var.existing_workspace_key : null
  }
}
