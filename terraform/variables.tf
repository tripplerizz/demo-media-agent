# variables.tf — all root inputs for the Marketing Media Agentic System.
# Every value is parameterized — no hardcoded project/region/names.

##############################
# Core project / location
##############################

variable "project_id" {
  description = "Target GCP project ID (assumed a new, empty project)."
  type        = string
}

variable "region" {
  description = "Primary GCP region for the VPC subnet, buckets, and (by default) Agent Engine, e.g. \"us-central1\"."
  type        = string
}

variable "gemini_location" {
  description = "Vertex AI location for the Gemini image/video models. These models are served from the \"global\" endpoint."
  type        = string
  default     = "global"
}

variable "agent_engine_location" {
  description = "Region in which Vertex AI Agent Engine is deployed. Defaults to var.region when left empty."
  type        = string
  default     = ""
}

##############################
# Labels
##############################

variable "labels" {
  description = "Common resource labels applied to all labelable resources (e.g. { env = \"dev\", app = \"marketing-media-agent\" })."
  type        = map(string)
  default     = {}
}

##############################
# IAM principals
##############################

variable "viewer_group_email" {
  description = "Google Group granted human read access (roles/storage.objectViewer) to output/upload buckets, e.g. \"gcp-marketing-media-viewers@example.com\". The ONLY way humans view objects. Empty => no human viewer binding (the group is created out-of-band and may not exist yet)."
  type        = string
  default     = ""
}

variable "agent_sa_id" {
  description = "Account ID (the part before @) for the agent runtime service account."
  type        = string
  default     = "my-agent-sa"
}

variable "create_deploy_sa" {
  description = "Whether to create a dedicated Terraform/CI deploy service account with the provisioning roles."
  type        = bool
  default     = false
}

variable "deploy_sa_id" {
  description = "Account ID (the part before @) for the optional Terraform/CI deploy service account."
  type        = string
  default     = "tf-deployer"
}

variable "deployer_principal" {
  description = "Optional IAM principal (user:.../serviceAccount:...) running `terraform apply`. When set, it is granted roles/iam.serviceAccountUser on the agent SA so the deploy provisioner can deploy Agent Engine running AS the agent SA. Leave empty to skip."
  type        = string
  default     = ""
}

##############################
# Buckets
##############################

variable "uploads_bucket_name" {
  description = "Name of the transient user-upload bucket. Defaults to a project-derived name."
  type        = string
  default     = ""
}

variable "brand_bucket_name" {
  description = "Name of the read-only brand-assets grounding bucket. Defaults to a project-derived name."
  type        = string
  default     = ""
}

variable "outputs_bucket_name" {
  description = "Name of the generated-media outputs bucket. Defaults to a project-derived name."
  type        = string
  default     = ""
}

variable "staging_bucket_name" {
  description = "Name of the Agent Engine staging bucket used by the deploy wrapper. Defaults to a project-derived name."
  type        = string
  default     = ""
}

variable "bucket_location" {
  description = "Location for all media buckets. Defaults to var.region when left empty (a regional location; set to \"US\"/\"EU\" for multi-region if desired)."
  type        = string
  default     = ""
}

variable "force_destroy" {
  description = "Whether buckets allow `force_destroy` (delete non-empty buckets). true for dev, false for prod."
  type        = bool
  default     = false
}

variable "uploads_lifecycle_age_days" {
  description = "Age in days after which objects in the uploads bucket are auto-deleted (transient storage)."
  type        = number
  default     = 30
}

variable "staging_lifecycle_age_days" {
  description = "Age in days after which objects in the Agent Engine staging bucket are auto-deleted."
  type        = number
  default     = 7
}

##############################
# Network
##############################

variable "network_name" {
  description = "Name of the project VPC created for the private Agent Engine runtime."
  type        = string
  default     = "marketing-media-vpc"
}

variable "subnet_cidr" {
  description = "Primary IPv4 CIDR range for the regional subnet hosting the PSC interface."
  type        = string
  default     = "10.10.0.0/24"
}

variable "enable_cloud_nat" {
  description = "Whether to provision Cloud Router + Cloud NAT for controlled outbound internet egress. Default false (no outbound internet)."
  type        = bool
  default     = false
}

##############################
# Agent Engine / models
##############################

variable "image_model" {
  description = "Vertex AI image model used by the Image Manipulation Agent."
  type        = string
  default     = "gemini-3.1-flash-image"
}

variable "video_model" {
  description = "Vertex AI video model used by the Video Processing Agent."
  type        = string
  default     = "veo-3.1-generate-001"
}

variable "agent_display_name" {
  description = "Display name for the deployed Agent Engine instance."
  type        = string
  default     = "marketing-media-orchestrator"
}

variable "agent_source_dir" {
  description = "Path (relative to the terraform/ root or absolute) to the ADK project root containing the app/ package and deployment/ scripts. Defaults to the repo root."
  type        = string
  default     = ".."
}

variable "agent_runtime_python_version" {
  description = "Python version the Agent Engine runtime should use for the deployed agent."
  type        = string
  default     = "3.12"
}
