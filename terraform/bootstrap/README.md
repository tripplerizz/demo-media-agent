# Bootstrap — remote Terraform state bucket

This config creates the **GCS bucket that holds the Terraform remote state** for
the main configuration. It runs ONCE, with a **local backend**, before any other
Terraform in this repo.

The state bucket is secure-by-default: uniform bucket-level access (UBLA) on,
public access prevention `enforced`, object versioning on, and a lifecycle rule
that keeps a bounded number of noncurrent (archived) versions.

## Run once

```bash
cd terraform/bootstrap

terraform init   # local backend

terraform apply \
  -var="project_id=my-marketing-media-project" \
  -var="location=us-central1" \
  -var="state_bucket_name=my-org-marketing-media-tfstate"
```

Note the `state_bucket_name` output.

## Then wire the main config's backend

Put the bucket name into the per-environment backend config, e.g.
`terraform/envs/dev/backend.tfvars`:

```hcl
bucket = "my-org-marketing-media-tfstate"
prefix = "marketing-media/dev"
```

Initialize the main config against that backend:

```bash
cd terraform
terraform init -backend-config=envs/dev/backend.tfvars
terraform plan  -var-file=envs/dev/dev.tfvars
terraform apply -var-file=envs/dev/dev.tfvars
```

## Migrating local bootstrap state (optional)

The bootstrap config keeps its own state locally (`terraform.tfstate` in this
directory). That is fine — the bootstrap rarely changes. If you prefer, you can
later migrate the bootstrap state into the state bucket too by adding a `backend
"gcs"` block to `bootstrap/main.tf` and running `terraform init -migrate-state`.

> The state bucket has `force_destroy = false` on purpose. To delete it you must
> first empty it and remove that guard — this prevents accidental loss of state.
