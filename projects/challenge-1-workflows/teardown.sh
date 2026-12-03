#!/usr/bin/env bash
# Remove everything deploy.sh created.
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a; source .env; set +a
fi
PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-cloud-architect}"
SA_NAME="${SA_NAME:-cloud-architect-sa}"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

echo "==> Deleting Cloud Run service ${SERVICE_NAME}"
gcloud run services delete "${SERVICE_NAME}" \
  --project "${PROJECT_ID}" --region "${REGION}" --quiet || true

echo "==> Removing service account ${SA_EMAIL}"
gcloud projects remove-iam-policy-binding "${PROJECT_ID}" \
  --member "serviceAccount:${SA_EMAIL}" --role "roles/aiplatform.user" \
  --condition None >/dev/null 2>&1 || true
gcloud iam service-accounts delete "${SA_EMAIL}" --project "${PROJECT_ID}" --quiet || true

# Source deploys push images to the shared cloud-run-source-deploy repository.
# Delete only this service's images; other projects may use the same repository.
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/cloud-run-source-deploy/${SERVICE_NAME}"
echo "==> Deleting container images ${IMAGE}"
gcloud artifacts docker images delete "${IMAGE}" --delete-tags --quiet || true

echo "Done. APIs and the Compute default SA's roles/run.builder grant stay in place."
