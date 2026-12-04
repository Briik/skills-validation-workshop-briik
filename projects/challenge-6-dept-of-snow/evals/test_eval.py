"""The storm-response eval set, run through ADK's AgentEvaluator (billable; needs .env).

    uv run pytest evals -v

AgentEvaluator reads test_config.json from this folder, runs every case in
storm_response.evalset.json through the dept_of_snow agents, scores it, and fails the test
if any criterion's average is below its threshold. Same thing from the CLI, with a
per-case table:

    ADK_EVAL_MODE=true uv run adk eval dept_of_snow evals/storm_response.evalset.json \
        --config_file_path evals/test_config.json --print_detailed_results
"""

from pathlib import Path

import pytest
from google.adk.evaluation.agent_evaluator import AgentEvaluator

pytestmark = pytest.mark.integration

EVALSET = Path(__file__).parent / "storm_response.evalset.json"


async def test_storm_response_evalset():
    await AgentEvaluator.evaluate(
        agent_module="dept_of_snow",
        eval_dataset_file_path_or_dir=str(EVALSET),
        num_runs=1,
    )
