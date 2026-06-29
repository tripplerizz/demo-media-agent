# main.tf — module wiring for the Marketing Media Agentic System.
#
# Dependency order (PRD §9):
#   apis -> network -> iam -> storage -> agent_engine
#
# Project-derived defaults are resolved here so callers may leave the *_name /
# location vars empty and still get deterministic, project-scoped names.

locals {
  # Resolve empty defaults to project-derived / region-derived values.
  uploads_bucket_name = var.uploads_bucket_name != "" ? var.uploads_bucket_name : "${var.project_id}-marketing-media-uploads"
  brand_bucket_name   = var.brand_bucket_name != "" ? var.brand_bucket_name : "${var.project_id}-marketing-brand-assets"
  outputs_bucket_name = var.outputs_bucket_name != "" ? var.outputs_bucket_name : "${var.project_id}-marketing-media-outputs"
  staging_bucket_name = var.staging_bucket_name != "" ? var.staging_bucket_name : "${var.project_id}-agent-engine-staging"

  bucket_location       = var.bucket_location != "" ? var.bucket_location : var.region
  agent_engine_location = var.agent_engine_location != "" ? var.agent_engine_location : var.region
}

# Enable required Google APIs first. Everything else depends on this.
module "apis" {
  source     = "./modules/apis"
  project_id = var.project_id
}

# VPC + subnet + PSC network attachment (the private interface for Agent Engine).
module "network" {
  source = "./modules/network"

  project_id       = var.project_id
  region           = var.region
  network_name     = var.network_name
  subnet_cidr      = var.subnet_cidr
  enable_cloud_nat = var.enable_cloud_nat

  depends_on = [module.apis]
}

# Service accounts + project-level role bindings + actAs for the deployer.
module "iam" {
  source = "./modules/iam"

  project_id         = var.project_id
  agent_sa_id        = var.agent_sa_id
  create_deploy_sa   = var.create_deploy_sa
  deploy_sa_id       = var.deploy_sa_id
  deployer_principal = var.deployer_principal

  depends_on = [module.apis]
}

# Four private buckets + member-level bucket IAM.
module "storage" {
  source = "./modules/storage"

  project_id          = var.project_id
  uploads_bucket_name = local.uploads_bucket_name
  brand_bucket_name   = local.brand_bucket_name
  outputs_bucket_name = local.outputs_bucket_name
  staging_bucket_name = local.staging_bucket_name
  bucket_location     = local.bucket_location
  force_destroy       = var.force_destroy

  uploads_lifecycle_age_days = var.uploads_lifecycle_age_days
  staging_lifecycle_age_days = var.staging_lifecycle_age_days

  agent_sa_member    = module.iam.agent_sa_member
  viewer_group_email = var.viewer_group_email

  labels = var.labels

  depends_on = [module.apis]
}

# Agent Engine deploy wrapper (null_resource + local-exec, keyed on source hash).
module "agent_engine" {
  source = "./modules/agent_engine"

  project_id      = var.project_id
  location        = local.agent_engine_location
  gemini_location = var.gemini_location

  agent_source_dir   = var.agent_source_dir
  agent_display_name = var.agent_display_name
  agent_sa_email     = module.iam.agent_sa_email
  network_attachment = module.network.network_attachment_id

  staging_bucket = local.staging_bucket_name
  uploads_bucket = local.uploads_bucket_name
  brand_bucket   = local.brand_bucket_name
  outputs_bucket = local.outputs_bucket_name

  image_model = var.image_model
  video_model = var.video_model

  # Ensure the agent only deploys after every dependency is in place.
  depends_on = [
    module.apis,
    module.network,
    module.storage,
    module.iam,
  ]
}
