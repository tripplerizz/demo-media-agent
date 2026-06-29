# Backend config for the DEV environment.
# Usage: terraform init -backend-config=envs/dev/backend.tfvars
# Replace <state-bucket> with the bucket created by terraform/bootstrap.
bucket = "REPLACE-WITH-STATE-BUCKET"
prefix = "marketing-media/dev"
