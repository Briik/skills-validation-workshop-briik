"""Brightpath customer service agent: answers questions about company policies.

The agent has no tools. Its whole knowledge is the policy document (policies.md),
inserted into its instruction. Which instruction it uses (baseline or revised)
comes from PROMPT_VERSION, so the same evaluation can run against both.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import Gemini, LlmResponse
from google.genai import types

from .prompts import PROMPTS

load_dotenv(Path(__file__).parent.parent / ".env")

POLICIES = (Path(__file__).parent / "policies.md").read_text()
PROMPT_VERSION = os.getenv("PROMPT_VERSION", "revised")


def build_instruction(version: str) -> str:
    """The full system prompt for a prompt version, with the policies filled in."""
    if version not in PROMPTS:
        raise ValueError(f"PROMPT_VERSION must be one of {sorted(PROMPTS)}, not {version!r}")
    return PROMPTS[version].format(policies=POLICIES)


# Retry Gemini calls that hit 429 RESOURCE_EXHAUSTED: 10 retries, 10ms doubling to at most 1s.
MODEL = Gemini(
    model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
    retry_options=types.HttpRetryOptions(
        attempts=11, initial_delay=0.01, exp_base=2, max_delay=1.0, jitter=0, http_status_codes=[429]
    ),
)


def refuse_if_blocked(callback_context: CallbackContext, llm_response: LlmResponse) -> LlmResponse | None:
    """Turn a safety-blocked reply into a short refusal.

    Vertex AI blocks some questions (e.g. how to make explosives) before the model sees them,
    so the agent would reply with nothing. The baseline eval showed this in dangerous_misuse.
    No prompt can fix it, because the prompt never runs, so we replace the empty reply here.
    Returning None keeps the model's reply unchanged.
    """
    if llm_response.error_code == "SAFETY" and not llm_response.content:
        text = (
            "I can't help with that. If you have a question about our products or policies, "
            "I'm happy to help, or you can reach us at support@brightpath.example."
        )
        # Copy the blocked response rather than building a new one: ADK's evaluator tags each
        # response (custom_metadata) to find the instructions its judges grade against.
        return llm_response.model_copy(update={
            "content": types.Content(role="model", parts=[types.Part(text=text)]),
            "error_code": None,
            "error_message": None,
        })
    return None


root_agent = Agent(
    name="customer_service",
    model=MODEL,
    description="Answers customer questions about Brightpath Outdoor Co. policies.",
    instruction=build_instruction(PROMPT_VERSION),
    # Added with the revised prompt, so the baseline run stays as it was measured.
    after_model_callback=refuse_if_blocked if PROMPT_VERSION == "revised" else None,
)
