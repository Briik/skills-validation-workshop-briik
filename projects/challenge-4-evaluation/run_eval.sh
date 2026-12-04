#!/usr/bin/env bash
# Run the evaluation dataset against one prompt version, and keep a copy of the results.
#
# Usage:  ./run_eval.sh baseline     (or: ./run_eval.sh revised)
# Output: adk eval's pass/fail summary, plus results/<version>.evalset_result.json
#         Compare two runs with: uv run python compare.py
set -euo pipefail
cd "$(dirname "$0")"

VERSION="${1:?usage: ./run_eval.sh baseline|revised}"
HISTORY=customer_service/.adk/eval_history

# adk eval runs every case in the eval set through the agent, then scores each response
# with the criteria in test_config.json. It exits non-zero if any case fails a threshold,
# so "|| true" keeps going and saves the results either way.
PROMPT_VERSION="${VERSION}" uv run adk eval customer_service customer_service/policy_questions.evalset.json \
  --config_file_path customer_service/test_config.json || true

# adk eval writes a timestamped result file per run; copy the newest one under a stable name.
mkdir -p results
latest=$(ls -t "${HISTORY}"/*.evalset_result.json | head -1)
cp "${latest}" "results/${VERSION}.evalset_result.json"
echo "Saved results/${VERSION}.evalset_result.json"
