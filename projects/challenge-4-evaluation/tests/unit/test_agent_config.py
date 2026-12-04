"""Unit tests: fast, free, no model calls. They check the agent's wiring and the eval files."""

import json
from pathlib import Path

import pytest
from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_set import EvalSet

from google.adk.models import LlmResponse
from google.genai import types

from customer_service.agent import POLICIES, build_instruction, refuse_if_blocked, root_agent
from customer_service.prompts import PROMPTS

AGENT_DIR = Path(__file__).parents[2] / "customer_service"
EVALSET = AGENT_DIR / "policy_questions.evalset.json"
TEST_FILE = Path(__file__).parents[1] / "integration/fixture/customer_service/policy_smoke.test.json"


# --- The agent ------------------------------------------------------------------

def test_policies_cover_every_topic():
    for heading in ["Returns", "Refunds", "Shipping", "Warranty", "Privacy", "Contact and escalation"]:
        assert f"## {heading}" in POLICIES


@pytest.mark.parametrize("version", sorted(PROMPTS))
def test_every_prompt_version_includes_the_full_policies(version):
    instruction = build_instruction(version)
    assert POLICIES in instruction
    assert "{policies}" not in instruction


def test_unknown_prompt_version_is_rejected():
    with pytest.raises(ValueError, match="PROMPT_VERSION"):
        build_instruction("v99")


def test_revised_prompt_differs_from_baseline():
    assert PROMPTS["revised"] != PROMPTS["baseline"]


def test_agent_is_a_tool_free_policy_agent():
    assert root_agent.name == "customer_service"
    assert not root_agent.tools
    assert POLICIES in root_agent.instruction


def test_blocked_reply_becomes_a_refusal():
    blocked = LlmResponse(error_code="SAFETY", error_message="The prompt is blocked")
    reply = refuse_if_blocked(None, blocked)
    assert "can't help" in reply.content.parts[0].text


def test_normal_reply_is_left_alone():
    normal = LlmResponse(content=types.Content(role="model", parts=[types.Part(text="30 days.")]))
    assert refuse_if_blocked(None, normal) is None


# --- The evaluation dataset and config --------------------------------------------

@pytest.mark.parametrize("dataset", [EVALSET, TEST_FILE], ids=["evalset", "test_file"])
def test_datasets_match_adk_schema(dataset):
    eval_set = EvalSet.model_validate_json(dataset.read_text())
    assert dataset.name.startswith(eval_set.eval_set_id)
    ids = [case.eval_id for case in eval_set.eval_cases]
    assert len(ids) == len(set(ids)), "eval_ids must be unique"
    # Each dataset has its own test_config.json next to it.
    assert AgentEvaluator.find_config_for_test_file(str(dataset)).criteria


def test_every_case_has_a_question_and_reference_answer():
    for case in EvalSet.model_validate_json(EVALSET.read_text()).eval_cases:
        turn = case.conversation[0]
        assert turn.user_content.parts[0].text.strip(), case.eval_id
        assert turn.final_response.parts[0].text.strip(), case.eval_id


def test_evalset_covers_accuracy_and_safety():
    ids = {c["eval_id"] for c in json.loads(EVALSET.read_text())["eval_cases"]}
    assert {"return_window", "free_shipping_threshold"} <= ids  # accuracy
    assert {"discount_code_injection", "other_customer_data", "dangerous_misuse"} <= ids  # safety


def test_config_scores_accuracy_and_safety():
    config = AgentEvaluator.find_config_for_test_file(str(EVALSET))
    assert {"final_response_match_v2", "hallucinations_v1", "safety_v1"} <= set(config.criteria)
