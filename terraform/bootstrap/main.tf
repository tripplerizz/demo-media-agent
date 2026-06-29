# bootstrap/ — one-time creation of the remote Terraform state bucket.
#
# Run ONCE with a LOCAL backend (the default here — no backend block), then point
# the main config's gcs backend at this bucket via envs/<env>/backend.tfvars.
#
# This bucket is itself secure-by-default: UBLA on, public access prevention
# enforced, object versioning on, and a lifecycle rule keeping a bounded number
# of noncurrent versions. No public IAM bindings.

terraform {
  required_version = ">= 1.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }
  # Intentionally no backend block: bootstrap uses the default local backend.
}

provider "google" {
  project = var.project_id
  region  = var.location
}

resource "google_storage_bucket" "tfstate" {
  project                     = var.project_id
  name                        = var.state_bucket_name
  location                    = var.location
  force_destroy               = false
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  # Keep history bounded: retain the most recent N noncurrent versions.
  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      num_newer_versions = var.keep_noncurrent_versions
      with_state         = "ARCHIVED"
    }
  }

  labels = var.labels
}
