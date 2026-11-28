terraform {
  required_version = ">= 1.5.7, < 2.0.0"

  required_providers {
    oci = {
      source  = "oracle/oci"
      version = "= 8.28.0"
    }
  }
}

provider "oci" {
  region = var.region
}

variable "region" {
  type = string
}

variable "compartment_ocid" {
  type = string
}

output "target_compartment_ocid" {
  value = var.compartment_ocid
}

output "deployment_region" {
  value = var.region
}
