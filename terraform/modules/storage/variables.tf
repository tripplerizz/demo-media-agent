variable "project_id" {
  description = "GCP project for the buckets."
  type        = string
}

variable "uploads_bucket_name" {
  description = "Name of the uploads bucket."
  type        = string
}

variable "brand_bucket_name" {
  description = "Name of the brand-assets bucket."
  type        = string
}

variable "outputs_bucket_name" {
  description = "Name of the outputs bucket."
  type        = string
}

variable "staging_bucket_name" {
  description = "Name of the Agent Engine staging bucket."
  type        = string
}

variable "bucket_location" {
  description = "Location for all buckets (regional or multi-region)."
  type        = string
}

variable "force_destroy" {
  description = "Whether buckets allow force_destroy."
  type        = bool
  default     = false
}

variable "uploads_lifecycle_age_days" {
  description = "Age (days) after which uploads objects are auto-deleted."
  type        = number
  default     = 30
}

variable "staging_lifecycle_age_days" {
  description = "Age (days) after which staging objects are auto-deleted."
  type        = number
  default     = 7
}

variable "agent_sa_member" {
  description = "Agent SA IAM member string, e.g. \"serviceAccount:my-agent-sa@<project>.iam.gserviceaccount.com\"."
  type        = string
}

variable "viewer_group_email" {
  description = "Viewer Google Group email (bound as group:<email> for objectViewer). Empty => bindings skipped."
  type        = string
  default     = ""
}

variable "labels" {
  description = "Labels applied to every bucket."
  type        = map(string)
  default     = {}
}
