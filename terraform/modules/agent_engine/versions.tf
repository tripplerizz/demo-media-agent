# This module uses null_resource (provisioner deploy wrapper).
terraform {
  required_providers {
    null = {
      source  = "hashicorp/null"
      version = "~> 3.0"
    }
  }
}
