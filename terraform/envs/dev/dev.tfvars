# DEV environment variable values.
# Usage: terraform plan/apply -var-file=envs/dev/dev.tfvars

project_id = "REPLACE-WITH-DEV-PROJECT-ID"
region     = "us-central1"

gemini_location = "global"

viewer_group_email = "gcp-marketing-media-viewers@example.com"

# Principal running apply (granted serviceAccountUser on the agent SA). Optional.
# deployer_principal = "user:you@example.com"
deployer_principal = ""

# No outbound internet by default (PRD §4.2).
enable_cloud_nat = false

# Dev allows tearing down non-empty buckets.
force_destroy = true

labels = {
  env = "dev"
  app = "marketing-media-agent"
}
