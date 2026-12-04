"""ads_policy_rag answers from the ADS documents (billable: one Gemini call with RAG retrieval).

    uv run pytest -m integration
"""

import pytest
from google.adk.runners import InMemoryRunner
from google.genai import types

from dept_of_snow.tools.policy_agent_tool import create_policy_agent_tool


@pytest.mark.integration
async def test_policy_answer_is_grounded_in_ads_documents():
    runner = InMemoryRunner(agent=create_policy_agent_tool().agent, app_name="policy_test")
    session = await runner.session_service.create_session(app_name="policy_test", user_id="test")
    question = types.Content(role="user", parts=[types.Part(text="What wind and visibility readings force a closure?")])
    grounded, answer = False, ""
    async for event in runner.run_async(user_id="test", session_id=session.id, new_message=question):
        grounded |= bool(event.grounding_metadata and event.grounding_metadata.grounding_chunks)
        answer += "".join(p.text or "" for p in (event.content.parts if event.content else []) or [] if not p.thought)
    assert grounded, "no RAG retrieval happened"
    assert "50 mph" in answer and "1/8" in answer, answer  # ADS-OPS-204 §3 WIND_VIS
