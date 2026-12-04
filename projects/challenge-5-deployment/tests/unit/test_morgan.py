"""Unit tests for Morgan's wiring: free and fast, no model calls.

They check the parts of the agent that must not drift. How Morgan actually answers
is model behaviour, checked by hand with agents-cli run and in Gemini Enterprise.
"""

from google.adk.tools import google_search

from app.agent import INSTRUCTION, app, root_agent


def test_agent_identity_matches_the_manifest():
    assert root_agent.name == "morgan"
    assert app.name == "app"
    assert app.root_agent is root_agent


def test_model_and_retry_rule():
    assert root_agent.model.model.startswith("gemini-")
    retry = root_agent.model.retry_options
    assert retry.attempts == 11 and retry.http_status_codes == [429]


def test_only_tool_is_google_search():
    assert root_agent.tools == [google_search]


def test_instruction_carries_the_persona_rules():
    text = INSTRUCTION.lower()
    assert "senior strategy consultant" in text
    assert "not a certified or licensed advisor" in text
    assert "really good business school" in text
    assert "never name a school" in text
    assert "every answer" in text
