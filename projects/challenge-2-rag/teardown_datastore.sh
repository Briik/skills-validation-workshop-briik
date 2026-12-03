#!/usr/bin/env bash
# Delete everything setup_datastore.sh created: the Vertex AI Search data store and the bucket.
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a; source .env; set +a
fi
PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
DATA_STORE_ID="${DATA_STORE_ID:-yard-leaves-corpus}"
BUCKET="gs://${PROJECT_ID}-yard-leaves-corpus"

echo "==> Deleting data store ${DATA_STORE_ID}"
curl -sS -X DELETE \
  "https://discoveryengine.googleapis.com/v1/projects/${PROJECT_ID}/locations/global/collections/default_collection/dataStores/${DATA_STORE_ID}" \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "x-goog-user-project: ${PROJECT_ID}" | grep -E '"name"|"message"' || true

echo "==> Deleting bucket ${BUCKET}"
gcloud storage rm --recursive "${BUCKET}" --quiet || true

echo "Done. APIs stay enabled (no cost while unused)."
