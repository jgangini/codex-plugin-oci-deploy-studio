variable "objectstorage_namespace" {
  type = string
}

locals {
  bucket_inputs = {
@@BUCKETS@@
  }
  bucket_names = {
    for key, input in local.bucket_inputs : key => (input.mode == "new" ? input.new_name : input.existing_name)
  }
}

resource "terraform_data" "bucket_selection" {
  input = local.bucket_names

  lifecycle {
    precondition {
      condition = (
        alltrue([for name in values(local.bucket_names) : name != ""]) &&
        length(distinct([for name in values(local.bucket_names) : lower(name)])) == length(local.bucket_names)
      )
      error_message = "Each selected bucket must have a name distinct from the other buckets."
    }
  }
}

resource "oci_objectstorage_bucket" "deployment" {
  for_each = {
    for key, input in local.bucket_inputs : key => input.new_name if input.mode == "new"
  }
  depends_on = [terraform_data.bucket_selection]

  compartment_id = var.compartment_ocid
  namespace      = var.objectstorage_namespace
  name           = each.value
  access_type    = "NoPublicAccess"
  storage_tier   = "Standard"
  versioning     = "Enabled"
}

data "oci_objectstorage_bucket" "existing" {
  for_each = {
    for key, input in local.bucket_inputs : key => input.existing_name if input.mode == "existing"
  }
  depends_on = [terraform_data.bucket_selection]

  namespace = var.objectstorage_namespace
  name      = each.value

  lifecycle {
    postcondition {
      condition     = self.compartment_id == var.compartment_ocid && self.access_type == "NoPublicAccess" && self.storage_tier == "Standard"
      error_message = "Select a private Standard bucket in the target compartment."
    }
  }
}

output "bucket_names" {
  value = merge(
    { for key, bucket in oci_objectstorage_bucket.deployment : key => bucket.name },
    { for key, bucket in data.oci_objectstorage_bucket.existing : key => bucket.name },
  )
}
