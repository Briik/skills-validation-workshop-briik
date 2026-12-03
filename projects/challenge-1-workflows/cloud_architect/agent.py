"""Cloud Architecture Advisor: a multi-agent ADK graph workflow.

Flow (see README.md for a diagram):

    START -> intake_agent -> route_request
        "ARCHITECTURE" -> researcher -> validator -> refiner -> ask_user -> review_feedback
                                                       ^                         |
                                                       +-------- "REVISE" -------+
                                                                 "DONE"  -> finish
        "QUICK"        -> quick_answer_agent
        "OFF_TOPIC"    -> off_topic_agent

Every agent saves its result to session state with `output_key`, and later
agents read it back with `{key}` placeholders in their instructions. That is
how data is handed from one agent to the next.
"""

import os
from typing import Literal

from dotenv import load_dotenv
from google.adk import Agent, Context, Event, Workflow
from google.adk.events import RequestInput
from google.adk.models import Gemini
from google.adk.tools import google_search
from google.genai import types
from pydantic import BaseModel, Field

# Load .env from the project folder so the model name is available at import time.
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

MAX_REVISIONS = 3  # How many times the user may ask the refiner to try again.

# Retry Gemini calls that fail with 429 RESOURCE_EXHAUSTED (quota / rate limit).
# Exponential backoff: 10ms, 20ms, 40ms ... capped at 1s, for at most 10 retries.
RETRY_ON_RATE_LIMIT = types.HttpRetryOptions(
    attempts=11,  # the original call + 10 retries
    initial_delay=0.01,  # seconds: first wait is 10ms
    exp_base=2,  # double the wait after each failed attempt
    max_delay=1.0,  # never wait more than 1s between attempts
    jitter=0,  # no random extra delay, so the waits stay within the bounds above
    http_status_codes=[429],  # retry only RESOURCE_EXHAUSTED
)

# One model object shared by every agent, so they all get the same retry policy.
MODEL = Gemini(
    model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
    retry_options=RETRY_ON_RATE_LIMIT,
)


# ---------------------------------------------------------------------------
# 1. Intake: classify the request so the workflow can route it.
# ---------------------------------------------------------------------------
class RequestClassification(BaseModel):
    """Structured output of the intake agent, stored in state["request"]."""

    category: Literal["ARCHITECTURE", "QUICK", "OFF_TOPIC"] = Field(
        description=(
            "ARCHITECTURE: the user wants a solution designed or reviewed on "
            "Google Cloud. QUICK: a short factual question about a Google Cloud "
            "product. OFF_TOPIC: anything else."
        )
    )
    summary: str = Field(
        description="The user's need restated in one or two precise sentences, "
        "including any constraints they mentioned (budget, scale, region...)."
    )


intake_agent = Agent(
    name="intake_agent",
    model=MODEL,
    description="Classifies the incoming request.",
    instruction="""You are the front desk of a Google Cloud architecture advisory team.
Classify the user's request and restate it precisely.""",
    output_schema=RequestClassification,
    output_key="request",  # -> state["request"] = {"category": ..., "summary": ...}
)


def route_request(ctx: Context):
    """Code (not an LLM) decides which branch runs, based on the classification."""
    request = ctx.state["request"]
    # Start with a clean slate for the human-review loop.
    ctx.state["revision_count"] = 0
    ctx.state["user_feedback"] = "None yet."
    return Event(route=request["category"], output=request["summary"])


# ---------------------------------------------------------------------------
# 2. The architecture pipeline: research -> validate -> refine.
# ---------------------------------------------------------------------------
researcher = Agent(
    name="researcher",
    model=MODEL,
    description="Researches Google Cloud services and best practices.",
    instruction="""You are a Google Cloud solutions researcher.

The request to research:
{request}

Use Google Search to find current, official guidance (cloud.google.com docs,
Architecture Center, pricing pages). Produce research notes covering:
- Candidate Google Cloud services and why each fits
- Relevant reference architectures or best practices
- Key limits, quotas, pricing considerations and trade-offs
Cite the URL for each fact. Notes only; do not write the final answer.""",
    tools=[google_search],
    output_key="research",  # -> state["research"]
)


class ValidationReport(BaseModel):
    """Structured critique of the research, stored in state["validation"]."""

    meets_requirements: bool = Field(
        description="True if the research fully covers the user's request."
    )
    issues: list[str] = Field(
        description="Gaps, errors, outdated or unsupported claims, or risks found."
    )
    recommendations: list[str] = Field(
        description="Concrete fixes the refiner should apply."
    )


validator = Agent(
    name="validator",
    model=MODEL,
    description="Checks the research for accuracy, completeness and risk.",
    instruction="""You are a skeptical principal cloud architect reviewing a junior's research.

User request:
{request}

Research notes:
{research}

Check the notes against the request and the Google Cloud Architecture Framework
pillars (security, reliability, cost, performance, operations). Flag anything
missing, wrong, unsupported by a source, or risky.""",
    output_schema=ValidationReport,
    output_key="validation",  # -> state["validation"]
)


refiner = Agent(
    name="refiner",
    model=MODEL,
    description="Writes the final architecture recommendation.",
    instruction="""You are a Google Cloud architect writing the final recommendation.

User request:
{request}

Research notes:
{research}

Validator's review (fix every issue it lists):
{validation}

Feedback from the user on your previous draft (apply it if present):
{user_feedback}

Previous draft (empty on the first attempt):
{draft?}

Write a concise recommendation in Markdown with these sections:
## Summary
## Proposed architecture (bullet list of services and how they connect)
## Why this design (key trade-offs)
## Cost and operations notes
## Sources""",
    output_key="draft",  # -> state["draft"]
)


# ---------------------------------------------------------------------------
# 3. Bonus: human in the loop. Ask the user whether the answer is adequate.
# ---------------------------------------------------------------------------
def ask_user(ctx: Context):
    """Pause the workflow until the user replies."""
    yield RequestInput(
        message=(
            "Is this recommendation adequate? Reply 'yes' to finish, "
            "or describe what should change."
        )
    )


def review_feedback(ctx: Context, node_input):
    """The user's reply arrives here. Finish, or loop back to the refiner."""
    reply = str(node_input).strip()
    if reply.lower().rstrip(".!") in {"yes", "y", "ok", "looks good", "adequate"}:
        return Event(route="DONE")

    ctx.state["revision_count"] += 1
    if ctx.state["revision_count"] > MAX_REVISIONS:
        return Event(route="DONE")

    ctx.state["user_feedback"] = reply  # The refiner reads this via {user_feedback}.
    return Event(route="REVISE")


def finish(ctx: Context):
    revisions = ctx.state["revision_count"]
    return Event(
        message=f"Done. Final recommendation delivered after {revisions} revision(s)."
    )


# ---------------------------------------------------------------------------
# 4. Simple branches for requests that don't need the full pipeline.
# ---------------------------------------------------------------------------
quick_answer_agent = Agent(
    name="quick_answer_agent",
    model=MODEL,
    description="Answers short factual Google Cloud questions.",
    instruction="""Answer this Google Cloud question in a few sentences,
grounded in Google Search results, and cite one official source URL.

Question: {request}""",
    tools=[google_search],
)

off_topic_agent = Agent(
    name="off_topic_agent",
    model=MODEL,
    description="Politely declines requests outside Google Cloud architecture.",
    instruction="""The user asked something outside Google Cloud architecture:
{request}

Reply in two sentences: say what you can help with, and give one example question.""",
)


# ---------------------------------------------------------------------------
# 5. The root agent: a graph workflow wiring everything together.
# ---------------------------------------------------------------------------
root_agent = Workflow(
    name="cloud_architect",
    edges=[
        ("START", intake_agent, route_request),
        (
            route_request,
            {
                "ARCHITECTURE": researcher,
                "QUICK": quick_answer_agent,
                "OFF_TOPIC": off_topic_agent,
            },
        ),
        (researcher, validator, refiner, ask_user, review_feedback),
        (review_feedback, {"REVISE": refiner, "DONE": finish}),
    ],
)
