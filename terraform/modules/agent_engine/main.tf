# modules/agent_engine — deploy wrapper for Vertex AI Agent Engine.
#
# There is NO reliably-GA native Terraform resource for Vertex AI Agent Engine /
# Reasoning Engine, so we wrap the ADK/Vertex SDK deploy in a null_resource +
# local-exec provisioner. The trigger is keyed on a source hash of the app/
# package so unrelated `apply`s don't redeploy the agent.
#
# The agent is deployed with a PRIVATE PSC interface via --network-attachment, so
# the runtime has no public endpoint.
#
# NOTE: the deploy provisioner requires the ADK project dependencies installed
# (uv/pip) and authenticated gcloud/ADC on the apply host. The deploy script
# (deployment/deploy_agent_engine.py) writes the resulting Agent Engine resource
# id to deployment_metadata.json; registration into Gemini Enterprise is a
# separate step (see README §register).

locals {
  # Hash every file under the app/ package so a code change re-triggers deploy.
  source_hash = sha1(join("", [
    for f in fileset("${var.agent_source_dir}/app", "**") :
    filesha1("${var.agent_source_dir}/app/${f}")
  ]))

  # Runtime env vars for the deployed agent. Held in one local so the exact
  # string is both the --env-vars argument and a redeploy trigger — an env var
  # change alone must re-run the deploy. GOOGLE_GENAI_USE_VERTEXAI routes the
  # google-genai / ADK model calls through Vertex AI (required by newer SDKs).
  env_vars = "GEMINI_LOCATION=${var.gemini_location},MEDIA_UPLOADS_BUCKET=${var.uploads_bucket},MEDIA_BRAND_BUCKET=${var.brand_bucket},MEDIA_OUTPUTS_BUCKET=${var.outputs_bucket},IMAGE_MODEL=${var.image_model},VIDEO_MODEL=${var.video_model},GOOGLE_GENAI_USE_VERTEXAI=TRUE"
}

resource "null_resource" "deploy" {
  triggers = {
    source_hash        = local.source_hash
    display_name       = var.agent_display_name
    network_attachment = var.network_attachment
    sa                 = var.agent_sa_email
    location           = var.location
    gemini_location    = var.gemini_location
    env_vars           = local.env_vars
    # Runtime dependency floors live outside app/, so hash the requirements
    # file too — a dependency bump must also redeploy.
    requirements_hash = filesha1("${var.agent_source_dir}/deployment/requirements.txt")
  }

  provisioner "local-exec" {
    working_dir = var.agent_source_dir
    interpreter = ["bash", "-c"]
    # `uv run` executes against the project's locked venv, so the deploy no
    # longer depends on whatever `python3` happens to be on the apply host's
    # PATH (stale system packages were breaking fresh-clone deploys).
    command = <<-EOT
      uv run python3 deployment/deploy_agent_engine.py \
        --project ${var.project_id} --location ${var.location} \
        --display-name '${var.agent_display_name}' \
        --service-account ${var.agent_sa_email} \
        --network-attachment '${var.network_attachment}' \
        --staging-bucket ${var.staging_bucket} \
        --requirements-file deployment/requirements.txt \
        --env-vars '${local.env_vars}'
    EOT
  }
}
