#!/usr/bin/env bash
# Create the Vertex AI Search data store (the RAG corpus) and import data/*.md into it.
#
#   gcloud        enables APIs, creates a Cloud Storage bucket, uploads the documents
#   REST (curl)   Discovery Engine API: create the data store, import from the bucket
#                 (there is no gcloud command for Vertex AI Search data stores)
#
# Usage:   ./setup_datastore.sh        (safe to re-run: it re-imports the documents)
# Remove:  ./teardown_datastore.sh
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a; source .env; set +a
fi
PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
DATA_STORE_ID="${DATA_STORE_ID:-yard-leaves-corpus}"
BUCKET="gs://${PROJECT_ID}-yard-leaves-corpus"
BUCKET_LOCATION="${BUCKET_LOCATION:-us-central1}"
# Vertex AI Search data stores live in "global" (or "us"/"eu" for data residency).
API="https://discoveryengine.googleapis.com/v1/projects/${PROJECT_ID}/locations/global/collections/default_collection"

# Every REST call: authenticate as you, and bill/quota the lab project.
call() {
  curl -sS -X "$1" "$2" \
    -H "Authorization: Bearer $(gcloud auth print-access-token)" \
    -H "x-goog-user-project: ${PROJECT_ID}" \
    -H "Content-Type: application/json" \
    ${3:+-d "$3"}
}

# --- 1. APIs -------------------------------------------------------------------
echo "==> Enabling APIs"
gcloud services enable discoveryengine.googleapis.com storage.googleapis.com aiplatform.googleapis.com \
  --project "${PROJECT_ID}"

# --- 2. Upload the corpus to Cloud Storage ------------------------------------
echo "==> Uploading data/*.md and data/cells/*.md to ${BUCKET}/docs"
gcloud storage buckets describe "${BUCKET}" --project "${PROJECT_ID}" >/dev/null 2>&1 \
  || gcloud storage buckets create "${BUCKET}" --project "${PROJECT_ID}" \
       --location "${BUCKET_LOCATION}" --uniform-bucket-level-access
gcloud storage rsync data "${BUCKET}/docs" --recursive --delete-unmatched-destination-objects \
  --exclude '.*\.json$'

# --- 3. Create the data store (unstructured documents, generic search) --------
echo "==> Creating data store ${DATA_STORE_ID}"
if call GET "${API}/dataStores/${DATA_STORE_ID}" | grep -q '"name"'; then
  echo "    already exists"
else
  call POST "${API}/dataStores?dataStoreId=${DATA_STORE_ID}" '{
    "displayName": "Yard leaves corpus",
    "industryVertical": "GENERIC",
    "solutionTypes": ["SOLUTION_TYPE_SEARCH"],
    "contentConfig": "CONTENT_REQUIRED"
  }' >/dev/null
  # Creation usually completes immediately; wait until the data store is readable.
  until call GET "${API}/dataStores/${DATA_STORE_ID}" | grep -q '"name"'; do sleep 5; done
  echo "    created"
fi

# --- 4. Import (or re-import) the documents -----------------------------------
# reconciliationMode FULL makes the data store mirror the bucket exactly.
echo "==> Importing documents (indexing usually takes 5-15 minutes)"
op=$(call POST "${API}/dataStores/${DATA_STORE_ID}/branches/default_branch/documents:import" "{
  \"gcsSource\": {\"inputUris\": [\"${BUCKET}/docs/*.md\", \"${BUCKET}/docs/cells/*.md\"], \"dataSchema\": \"content\"},
  \"reconciliationMode\": \"FULL\"
}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')
while true; do
  status=$(call GET "https://discoveryengine.googleapis.com/v1/${op}")
  if grep -q '"done": true' <<<"${status}"; then break; fi
  echo "    still importing..."; sleep 20
done
python3 -c '
import json, sys
op = json.loads(sys.argv[1])
meta = op.get("metadata", {})
ok, failed = meta.get("successCount", 0), meta.get("failureCount", 0)
print(f"    imported: {ok}  failed: {failed}")
for e in op.get("response", {}).get("errorSamples", []) + ([op["error"]] if "error" in op else []):
    print("    error:", e.get("message"))
' "${status}"

echo
echo "Data store: projects/${PROJECT_ID}/locations/global/collections/default_collection/dataStores/${DATA_STORE_ID}"
echo "Search results can lag the import by a few minutes while the index finishes building."
