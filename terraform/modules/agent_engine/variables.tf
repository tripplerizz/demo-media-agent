variable "project_id" {
  description = "GCP project to deploy the Agent Engine into."
  type        = string
}

variable "location" {
  description = "Region for the Agent Engine deployment."
  type        = string
}

variable "gemini_location" {
  description = "Vertex AI location for the Gemini image/video models (\"global\"). Passed to the runtime as GEMINI_LOCATION — GOOGLE_CLOUD_LOCATION is reserved by Agent Engine, which injects the deploy region into it."
  type        = string
}

variable "agent_source_dir" {
  description = "Path to the ADK project root containing app/ and deployment/. The provisioner's working_dir."
  type        = string
}

variable "agent_display_name" {
  description = "Display name for the deployed Agent Engine instance."
  type        = string
}

variable "agent_sa_email" {
  description = "Email of the service account the Agent Engine runtime runs as."
  type        = string
}

variable "network_attachment" {
  description = "Full PSC network attachment id (projects/<p>/regions/<r>/networkAttachments/<n>) for the private interface."
  type        = string
}

variable "staging_bucket" {
  description = "Name of the Agent Engine staging bucket."
  type        = string
}

variable "uploads_bucket" {
  description = "Name of the uploads bucket (passed to runtime env)."
  type        = string
}

variable "brand_bucket" {
  description = "Name of the brand-assets bucket (passed to runtime env)."
  type        = string
}

variable "outputs_bucket" {
  description = "Name of the outputs bucket (passed to runtime env)."
  type        = string
}

variable "image_model" {
  description = "Image model id (passed to runtime env)."
  type        = string
}

variable "video_model" {
  description = "Video model id (passed to runtime env)."
  type        = string
}
