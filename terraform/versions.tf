# versions.tf — Terraform & provider version pinning + remote state backend.
#
# Provider major version pinned to the CURRENT hashicorp/google major line (7.x;
# latest at authoring time was 7.37.0). Both google and google-beta are pinned to
# "~> 7.0" so minor/patch upgrades are allowed but a major bump is not.
#
# The GCS backend is declared PARTIAL — bucket/prefix are supplied at init time:
#   terraform init -backend-config=envs/dev/backend.tfvars
# This keeps environment-specific state location out of code (PRD §5.1).

terraform {
  required_version = ">= 1.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 7.0"
    }
    null = {
      source  = "hashicorp/null"
      version = "~> 3.0"
    }
  }

  backend "gcs" {}
}
