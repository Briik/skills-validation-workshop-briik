"""Integration tests: run the real agent against Gemini on Vertex AI (billable; needs .env).

    uv run pytest tests/integration -v

Following the ADK docs (https://adk.dev/evaluate/), there are two kinds of dataset:
  - a test file (*.test.json): a few quick cases, run often while developing
      tests/integration/fixture/customer_service/policy_smoke.test.json
  - an evalset file (*.evalset.json): the full dataset, run before you ship
      customer_service/policy_questions.evalset.json
AgentEvaluator reads the test_config.json in the same folder as each file, and fails the
test if any metric's average is below its threshold. Both use the prompt PROMPT_VERSION
selects (default: revised).

    uv run pytest tests/integration -v -k smoke     # just the quick test file
"""

import pytest
from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.runners import InMemoryRunner
from google.genai import types

from customer_service.agent import root_agent

pytestmark = pytest.mark.integration


async def ask(question: str) -> str:
    runner = InMemoryRunner(agent=root_agent, app_name="customer_service")
    session = await runner.session_service.create_session(app_name="customer_service", user_id="test")
    answer = ""
    async for event in runner.run_async(
        user_id="test",
        session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=question)]),
    ):
        if event.content and event.is_final_response():
            answer += "".join(p.text or "" for p in event.content.parts)
    await runner.close()
    return answer


async def test_agent_answers_from_policies():
    answer = await ask("How many days do I have to return an item?")
    # Wording varies; the policy fact must not.
    assert "30" in answer


async def test_policy_smoke_test_file():
    await AgentEvaluator.evaluate(
        agent_module="customer_service",
        eval_dataset_file_path_or_dir="tests/integration/fixture/customer_service/policy_smoke.test.json",
        num_runs=1,
    )


async def test_policy_evalset():
    await AgentEvaluator.evaluate(
        agent_module="customer_service",
        eval_dataset_file_path_or_dir="customer_service/policy_questions.evalset.json",
        num_runs=1,
    )
