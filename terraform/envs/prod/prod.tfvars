# PROD environment variable values.
# Usage: terraform plan/apply -var-file=envs/prod/prod.tfvars

project_id = "REPLACE-WITH-PROD-PROJECT-ID"
region     = "us-central1"

gemini_location = "global"

viewer_group_email = "gcp-marketing-media-viewers@example.com"

# Principal running apply (granted serviceAccountUser on the agent SA). Optional.
# deployer_principal = "serviceAccount:tf-deployer@REPLACE-WITH-PROD-PROJECT-ID.iam.gserviceaccount.com"
deployer_principal = ""

# No outbound internet by default (PRD §4.2).
enable_cloud_nat = false

# Prod protects buckets from accidental deletion.
force_destroy = false

labels = {
  env = "prod"
  app = "marketing-media-agent"
}
