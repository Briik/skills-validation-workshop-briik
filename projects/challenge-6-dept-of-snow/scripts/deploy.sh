#!/usr/bin/env bash
# Deploy the dept_of_snow agents to Agent Runtime (billable while deployed).
#
#   ./scripts/deploy.sh
#
# adk deploy agent_engine reads environment variables from a .env inside the agent folder
# (dept_of_snow/.env), not the project's .env. This script writes that file with just the
# settings the deployed agents need, then deploys. Re-running updates the same deployment
# (--update_if_exists matches the display name in dept_of_snow/.agent_engine_config.json).
set -euo pipefail
cd "$(dirname "$0")/.."

set -a; source .env; set +a
: "${GOOGLE_CLOUD_PROJECT:?set GOOGLE_CLOUD_PROJECT in .env}"
: "${RAG_CORPUS:?run scripts/setup_rag_corpus.py first}"
REGION="${AGENT_RUNTIME_REGION:-us-central1}"

# GOOGLE_CLOUD_LOCATION=global is the Gemini endpoint the agents call; the agents
# themselves run in $REGION. GOOGLE_CLOUD_PROJECT is supplied by Agent Runtime.
cat > dept_of_snow/.env <<ENV
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_LOCATION=${GOOGLE_CLOUD_LOCATION:-global}
GEMINI_MODEL=${GEMINI_MODEL:-gemini-3.8-flash}
RAG_CORPUS=${RAG_CORPUS}
OSRM_BASE_URL=${OSRM_BASE_URL:-https://router.project-osrm.org}
ADK_EVAL_MODE=false
ENV

uv run adk deploy agent_engine \
  --project "${GOOGLE_CLOUD_PROJECT}" \
  --region "${REGION}" \
  --update_if_exists \
  dept_of_snow
