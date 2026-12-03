"""Yard Leaves Advisor: a root agent that routes questions to two grounded sub-agents.

    user ──> yard_leaves (root, routes)
               ├── yard_records_agent  -> Vertex AI Search data store (private RAG corpus)
               └── web_search_agent    -> Google Search (live, public information)

Grounding tools such as VertexAiSearchTool and google_search must be the only
tool on their agent, so each lives in its own sub-agent. The root agent calls
them as tools (AgentTool), which lets it ask one, the other, or both, and then
combine the answers.
"""

import os

from dotenv import load_dotenv
from google.adk import Agent
from google.adk.models import Gemini
from google.adk.tools import VertexAiSearchTool, google_search
from google.adk.tools.agent_tool import AgentTool
from google.genai import types

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
DATA_STORE_ID = os.getenv("DATA_STORE_ID", "yard-leaves-corpus")
DATA_STORE = (
    f"projects/{PROJECT}/locations/global/collections/default_collection/dataStores/{DATA_STORE_ID}"
)

# Retry Gemini calls that hit 429 RESOURCE_EXHAUSTED: 10 retries, 10ms doubling to at most 1s.
MODEL = Gemini(
    model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
    retry_options=types.HttpRetryOptions(
        attempts=11, initial_delay=0.01, exp_base=2, max_delay=1.0, jitter=0, http_status_codes=[429]
    ),
)

# ---------------------------------------------------------------------------
# Sub-agent 1: private search over the yard's own records (RAG).
# ---------------------------------------------------------------------------
yard_records_agent = Agent(
    name="yard_records_agent",
    model=MODEL,
    description=(
        "Searches the private yard records: the 120 ft x 70 ft grid (cells A1-G12), zones, trees, "
        "the current leaf survey (depth, volume and dry/wet weight per cell and zone), the leaf "
        "density handbook, the clearing and bagging plan, and the yard FAQ."
    ),
    instruction="""Answer the question using only the yard records returned by your search tool.
- Quote exact figures (cells, zones, inches, cu ft, cu yd, lbs, bags) as written in the records.
- Name the document each figure came from.
- If the records don't contain the answer, reply exactly: NOT IN YARD RECORDS, then say what is missing.""",
    tools=[VertexAiSearchTool(data_store_id=DATA_STORE, max_results=8)],
)

# ---------------------------------------------------------------------------
# Sub-agent 2: live public information from Google Search.
# ---------------------------------------------------------------------------
web_search_agent = Agent(
    name="web_search_agent",
    model=MODEL,
    description=(
        "Searches the public web for live or general information: weather forecasts, municipal "
        "leaf pickup rules, equipment, prices, and leaf science not specific to this yard."
    ),
    instruction="""Answer the question with Google Search. Be concise, give concrete facts,
and cite the source URL for each fact. Say when information depends on location or date.""",
    tools=[google_search],
)

# ---------------------------------------------------------------------------
# Root agent: decides which sub-agent(s) to call, then writes the answer.
# ---------------------------------------------------------------------------
root_agent = Agent(
    name="yard_leaves",
    model=MODEL,
    description="Answers questions about leaf accumulation in the user's yard.",
    instruction="""You help a homeowner manage the leaves in their 120 ft x 70 ft yard.

Route every question before answering:
1. Questions about THIS yard (grid cells, zones, trees, measured depth, volume, weight,
   bags, compost, clearing plan) -> call yard_records_agent.
2. Live or general questions (weather, rain forecast, local pickup rules, equipment,
   prices, general leaf facts) -> call web_search_agent.
3. Questions that need both (for example "will tomorrow's rain push any zone's bags over the
   weight limit?") -> call yard_records_agent first, then web_search_agent.
4. If yard_records_agent replies NOT IN YARD RECORDS, fall back to web_search_agent and
   say the answer is general, not from the yard's records.

Write the final answer yourself from what the sub-agents returned. Keep their exact figures
and sources. End with one line: "Sources: yard records", "Sources: Google Search" or
"Sources: yard records + Google Search".""",
    tools=[AgentTool(agent=yard_records_agent), AgentTool(agent=web_search_agent)],
)
