variable "project_id" {
  description = "GCP project that owns the remote-state bucket."
  type        = string
}

variable "location" {
  description = "Location for the state bucket (regional or multi-region, e.g. \"us-central1\" or \"US\")."
  type        = string
}

variable "state_bucket_name" {
  description = "Globally-unique name for the Terraform remote-state bucket."
  type        = string
}

variable "keep_noncurrent_versions" {
  description = "Number of most-recent noncurrent (archived) object versions to retain before older ones are deleted."
  type        = number
  default     = 10
}

variable "labels" {
  description = "Labels applied to the state bucket."
  type        = map(string)
  default = {
    app       = "marketing-media-agent"
    component = "tfstate"
  }
}
