#!/usr/bin/env bash
# Deploy the cloud_architect agent (with the ADK Web UI) to Cloud Run.
#
# Uses only Google CLIs:
#   gcloud            enables APIs, creates the runtime service account, grants IAM
#   adk deploy        packages the agent into a container and runs `gcloud run deploy --source`
#
# Usage:   ./deploy.sh            (reads GOOGLE_CLOUD_PROJECT etc. from .env)
# Remove:  ./teardown.sh
set -euo pipefail
cd "$(dirname "$0")"
export CLOUDSDK_CORE_DISABLE_PROMPTS=1  # accept gcloud's defaults (e.g. creating the image repo)

# --- Configuration ----------------------------------------------------------
# Values come from .env; anything already exported in your shell wins.
if [[ -f .env ]]; then
  set -a; source .env; set +a
fi
PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-us-central1}"                        # where Cloud Run runs
MODEL_LOCATION="${GOOGLE_CLOUD_LOCATION:-global}"      # where Gemini is called
GEMINI_MODEL="${GEMINI_MODEL:-gemini-3.8-flash}"
SERVICE_NAME="${SERVICE_NAME:-cloud-architect}"
SA_NAME="${SA_NAME:-cloud-architect-sa}"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Set GOOGLE_CLOUD_PROJECT in .env or run: gcloud config set project <id>" >&2
  exit 1
fi
echo "Project: ${PROJECT_ID} | Cloud Run region: ${REGION} | Model: ${GEMINI_MODEL} @ ${MODEL_LOCATION}"

# --- 1. Enable the APIs this deployment needs --------------------------------
echo "==> Enabling APIs (takes a minute the first time)"
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com \
  --project "${PROJECT_ID}"

# --- 2. A dedicated runtime identity with least privilege ---------------------
# The agent only needs to call Gemini on Vertex AI, so it gets roles/aiplatform.user.
echo "==> Ensuring service account ${SA_EMAIL}"
if ! gcloud iam service-accounts describe "${SA_EMAIL}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${SA_NAME}" \
    --project "${PROJECT_ID}" \
    --display-name "Cloud Architect agent (Cloud Run runtime)"
  sleep 10  # Give IAM a moment to see the new account.
fi
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member "serviceAccount:${SA_EMAIL}" \
  --role "roles/aiplatform.user" \
  --condition None >/dev/null

# Source deploys build the container with Cloud Build, which runs as the
# Compute Engine default service account. Give it the Cloud Run builder role.
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format 'value(projectNumber)')"
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member "serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role "roles/run.builder" \
  --condition None >/dev/null

# --- 3. Build and deploy with the ADK CLI -------------------------------------
# --with_ui           serve the ADK Web UI as well as the API
# --env ...           model settings for the container (override adk's defaults)
# --provider-args     extra flags passed straight to `gcloud run deploy`:
#   --max-instances=1     sessions live in memory, so keep every user on one
#                         instance (the human-review step needs its session)
#   --allow-unauthenticated   public URL (anyone can use it and spend quota)
echo "==> Deploying ${SERVICE_NAME} to Cloud Run"
uv run adk deploy cloud_run \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --service_name "${SERVICE_NAME}" \
  --app_name cloud_architect \
  --with_ui \
  --env "GOOGLE_GENAI_USE_VERTEXAI=true" \
  --env "GOOGLE_CLOUD_LOCATION=${MODEL_LOCATION}" \
  --env "GEMINI_MODEL=${GEMINI_MODEL}" \
  --provider-args "--service-account=${SA_EMAIL}" \
  --provider-args "--max-instances=1" \
  --provider-args "--allow-unauthenticated" \
  cloud_architect

# --- 4. Show the URL ----------------------------------------------------------
URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project "${PROJECT_ID}" --region "${REGION}" --format 'value(status.url)')"
echo
echo "Deployed. Open ${URL} and pick 'cloud_architect' in the ADK Web UI."
