variable "project_id" {
  description = "GCP project in which to enable the APIs."
  type        = string
}

variable "services" {
  description = "List of Google API service names to enable."
  type        = list(string)
  default = [
    "aiplatform.googleapis.com",
    "storage.googleapis.com",
    "discoveryengine.googleapis.com",
    "serviceusage.googleapis.com",
    "iamcredentials.googleapis.com",
    "compute.googleapis.com",
    "cloudresourcemanager.googleapis.com",
  ]
}
