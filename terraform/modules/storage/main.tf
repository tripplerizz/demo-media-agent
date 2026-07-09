# modules/storage — four private buckets + member-level bucket IAM.
#
# SECURITY (non-negotiable): every bucket has
#   uniform_bucket_level_access = true       (no per-object ACLs)
#   public_access_prevention    = "enforced" (can never be made public)
# No allUsers / allAuthenticatedUsers bindings exist anywhere.

locals {
  # Buckets that keep object version history.
  versioned = {
    uploads = false # transient inputs
    brand   = true  # grounding data — keep history
    outputs = true  # generated artifacts — keep history
    staging = false # build/staging scratch
  }
}

# ---- uploads: transient user inputs, lifecycle-deleted ----
resource "google_storage_bucket" "uploads" {
  project                     = var.project_id
  name                        = var.uploads_bucket_name
  location                    = var.bucket_location
  force_destroy               = var.force_destroy
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = var.labels

  versioning {
    enabled = local.versioned.uploads
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age = var.uploads_lifecycle_age_days
    }
  }
}

# ---- brand: read-only grounding data, versioned, no auto-delete ----
resource "google_storage_bucket" "brand" {
  project                     = var.project_id
  name                        = var.brand_bucket_name
  location                    = var.bucket_location
  force_destroy               = var.force_destroy
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = var.labels

  versioning {
    enabled = local.versioned.brand
  }
}

# ---- outputs: generated artifacts + HTML gallery, versioned, no auto-delete ----
resource "google_storage_bucket" "outputs" {
  project                     = var.project_id
  name                        = var.outputs_bucket_name
  location                    = var.bucket_location
  force_destroy               = var.force_destroy
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = var.labels

  versioning {
    enabled = local.versioned.outputs
  }
}

# ---- staging: Agent Engine build scratch, lifecycle-deleted ----
resource "google_storage_bucket" "staging" {
  project                     = var.project_id
  name                        = var.staging_bucket_name
  location                    = var.bucket_location
  force_destroy               = var.force_destroy
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = var.labels

  versioning {
    enabled = local.versioned.staging
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age = var.staging_lifecycle_age_days
    }
  }
}

#####################################################################
# Member-level bucket IAM (NOT authoritative — google_storage_bucket_iam_member)
#####################################################################

# Agent SA: read/write (objectUser) on uploads, outputs, staging.
resource "google_storage_bucket_iam_member" "agent_uploads" {
  bucket = google_storage_bucket.uploads.name
  role   = "roles/storage.objectUser"
  member = var.agent_sa_member
}

resource "google_storage_bucket_iam_member" "agent_outputs" {
  bucket = google_storage_bucket.outputs.name
  role   = "roles/storage.objectUser"
  member = var.agent_sa_member
}

resource "google_storage_bucket_iam_member" "agent_staging" {
  bucket = google_storage_bucket.staging.name
  role   = "roles/storage.objectUser"
  member = var.agent_sa_member
}

# Agent SA: read-only (objectViewer) on brand grounding data.
resource "google_storage_bucket_iam_member" "agent_brand" {
  bucket = google_storage_bucket.brand.name
  role   = "roles/storage.objectViewer"
  member = var.agent_sa_member
}

# Viewer Google Group: read-only on outputs AND uploads (the ONLY human access).
# Skipped when no group is supplied (the group is created out-of-band and may
# not exist yet in a fresh project).
resource "google_storage_bucket_iam_member" "viewers_outputs" {
  count = var.viewer_group_email != "" ? 1 : 0

  bucket = google_storage_bucket.outputs.name
  role   = "roles/storage.objectViewer"
  member = "group:${var.viewer_group_email}"
}

resource "google_storage_bucket_iam_member" "viewers_uploads" {
  count = var.viewer_group_email != "" ? 1 : 0

  bucket = google_storage_bucket.uploads.name
  role   = "roles/storage.objectViewer"
  member = "group:${var.viewer_group_email}"
}
