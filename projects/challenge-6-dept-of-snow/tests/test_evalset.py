"""The eval files are valid and only expect tools the agents actually have (offline)."""

import json
from pathlib import Path

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet

from project_paths import PROJECT_DIR
from test_mcp_stdio import EXPECTED_TOOLS

EVALS = PROJECT_DIR / "evals"
REAL_TOOLS = set().union(*EXPECTED_TOOLS.values()) | {"ads_policy_rag", "google_search_agent", "transfer_to_agent"}
AGENTS = {"field_dispatch_agent", "road_status_agent", "public_comms_agent"}


def load_evalset() -> EvalSet:
    return EvalSet.model_validate_json((EVALS / "storm_response.evalset.json").read_text())


def test_config_is_valid():
    config = EvalConfig.model_validate(json.loads((EVALS / "test_config.json").read_text()))
    assert config.criteria["tool_trajectory_avg_score"].threshold == 0.85


def test_four_scenarios_one_multi_turn():
    evalset = load_evalset()
    assert [len(c.conversation) for c in evalset.eval_cases] == [1, 1, 1, 3]


def test_expected_tools_exist():
    for case in load_evalset().eval_cases:
        for invocation in case.conversation:
            for call in invocation.intermediate_data.tool_uses:
                assert call.name in REAL_TOOLS, f"{case.eval_id}: unknown tool {call.name}"
                if call.name == "transfer_to_agent":
                    assert call.args["agent_name"] in AGENTS


def test_every_turn_has_rubrics_for_both_judges():
    # ADK's rubric judges raise an error on a turn with no rubrics of their type.
    for case in load_evalset().eval_cases:
        for invocation in case.conversation:
            kinds = {r.type for r in invocation.rubrics or []}
            assert {"FINAL_RESPONSE_QUALITY", "TOOL_USE_QUALITY"} <= kinds, invocation.invocation_id
