# Backend config for the PROD environment.
# Usage: terraform init -backend-config=envs/prod/backend.tfvars
# Replace <state-bucket> with the bucket created by terraform/bootstrap.
bucket = "REPLACE-WITH-STATE-BUCKET"
prefix = "marketing-media/prod"
