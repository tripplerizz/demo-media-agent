# DEV environment variable values.
# Usage: terraform plan/apply -var-file=envs/dev/dev.tfvars

project_id = "REPLACE-WITH-DEV-PROJECT-ID"
region     = "us-central1"

gemini_location = "global"

# Viewer Google Group granted read access to outputs/uploads. Created
# out-of-band; leave empty to skip the binding (add it later when the group exists).
viewer_group_email = ""

# Principal running apply (granted serviceAccountUser on the agent SA). Optional
# but recommended — without actAs rights the agent deploy step fails.
# deployer_principal = "user:you@example.com"
deployer_principal = ""

# No outbound internet by default.
enable_cloud_nat = false

# Dev allows tearing down non-empty buckets.
force_destroy = true

labels = {
  env = "dev"
  app = "marketing-media-agent"
}
