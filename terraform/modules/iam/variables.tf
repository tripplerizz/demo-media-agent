variable "project_id" {
  description = "GCP project for the service accounts and role bindings."
  type        = string
}

variable "agent_sa_id" {
  description = "Account ID (before the @) for the agent runtime service account."
  type        = string
}

variable "create_deploy_sa" {
  description = "Whether to create the optional Terraform/CI deploy service account."
  type        = bool
  default     = false
}

variable "deploy_sa_id" {
  description = "Account ID (before the @) for the optional deploy service account."
  type        = string
  default     = "tf-deployer"
}

variable "deployer_principal" {
  description = "Optional IAM principal (user:.../serviceAccount:...) granted roles/iam.serviceAccountUser on the agent SA. Empty => skipped."
  type        = string
  default     = ""
}
