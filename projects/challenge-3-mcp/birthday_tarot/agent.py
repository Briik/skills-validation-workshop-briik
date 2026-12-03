"""Birthday & Tarot Guide: a root agent that routes questions to two MCP-powered sub-agents.

    user ──> birthday_tarot (root, routes)
               ├── birthday_agent -> custom MCP server, birthday_mcp/server.py (stdio, launched by ADK)
               └── tarot_agent    -> Tarot Birth Card Calculator MCP server (remote, streamable HTTP)

Each sub-agent gets its tools from an McpToolset. ADK connects on first use, asks the
server for its tool list, and hands those tools to the model like any Python tool.
The root calls the sub-agents as tools (AgentTool), so it can chain them in one turn:
for example, generate a birthday, then look up its tarot cards.
"""

import os
import sys

from dotenv import load_dotenv
from google.adk import Agent
from google.adk.models import Gemini
from google.adk.tools.agent_tool import AgentTool
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import (
    StdioConnectionParams,
    StreamableHTTPConnectionParams,
)
from google.genai import types
from mcp import StdioServerParameters

PROJECT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
load_dotenv(os.path.join(PROJECT_DIR, ".env"))

TAROT_MCP_URL = os.getenv("TAROT_MCP_URL", "https://tarotbirthcardcalculator.com/mcp")

# Retry Gemini calls that hit 429 RESOURCE_EXHAUSTED: 10 retries, 10ms doubling to at most 1s.
MODEL = Gemini(
    model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
    retry_options=types.HttpRetryOptions(
        attempts=11, initial_delay=0.01, exp_base=2, max_delay=1.0, jitter=0, http_status_codes=[429]
    ),
)

# ---------------------------------------------------------------------------
# Sub-agent 1: our own MCP server. ADK starts it as a child process and talks
# to it over stdin/stdout, using the same Python that runs ADK (this project's .venv).
# ---------------------------------------------------------------------------
birthday_tools = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[os.path.join(PROJECT_DIR, "birthday_mcp", "server.py")],
        ),
        timeout=30,  # seconds to wait for the server to start
    ),
    tool_filter=["generate_birthday", "calculate_birthday", "validate_birthday"],
)

birthday_agent = Agent(
    name="birthday_agent",
    model=MODEL,
    description=(
        "Date tools: generates a random birthday (0001-01-01 to today), finds the date N days "
        "before or after a birthday, and checks whether a date is a real calendar date."
    ),
    instruction="""Answer with your birthday tools; never do date arithmetic in your head.
- Convert dates to YYYY-MM-DD before calling a tool (March 5th 1990 -> 1990-03-05).
- Convert other units to days first (2 weeks -> 14 days).
- Report the tool's date, weekday and any error exactly as returned.""",
    tools=[birthday_tools],
)

# ---------------------------------------------------------------------------
# Sub-agent 2: a public MCP server someone else hosts. ADK connects over HTTPS.
# Its tools: get_tarot_birth_cards(birth_date), get_tarot_year_card(birth_date, year).
# ---------------------------------------------------------------------------
tarot_tools = McpToolset(
    connection_params=StreamableHTTPConnectionParams(url=TAROT_MCP_URL, timeout=30),
    tool_filter=["get_tarot_birth_cards", "get_tarot_year_card"],
)

tarot_agent = Agent(
    name="tarot_agent",
    model=MODEL,
    description=(
        "Tarot tools: the tarot birth cards (personality and soul cards) for a birth date, and the "
        "tarot year card for a birth date and a chosen year (1000-9999)."
    ),
    instruction="""Answer with your tarot tools. Birth dates must be YYYY-MM-DD with a 4-digit year.
Give the cards with their numbers and keywords, the one-line reading, the calculation steps,
and the link to the full reading the tool returns.""",
    tools=[tarot_tools],
)

# ---------------------------------------------------------------------------
# Root agent: decides which sub-agent(s) to call, then writes the answer.
# ---------------------------------------------------------------------------
root_agent = Agent(
    name="birthday_tarot",
    model=MODEL,
    description="Answers questions about birthdays, dates and tarot birth cards.",
    instruction="""You help people explore birthdays and tarot birth cards.

Route every question before answering:
1. Date questions (random birthday, N days before/after a date, is a date real) -> call birthday_agent.
2. Tarot questions (birth cards, personality/soul card, year card) -> call tarot_agent.
3. Before sending a date the user typed to tarot_agent, call birthday_agent to validate it and get
   it as YYYY-MM-DD. If it is not a real date, say why and stop. Dates that came from
   birthday_agent are already valid.
4. Questions that need both (for example "a random birthday and its birth cards") -> call
   birthday_agent first, then pass its date to tarot_agent.
5. Anything else: say you can help with birthdays and tarot birth cards.

Write the final answer yourself from what the sub-agents returned. Keep their exact dates, card
names and links. End with one line: "Tools: birthday", "Tools: tarot" or "Tools: birthday + tarot".""",
    tools=[AgentTool(agent=birthday_agent), AgentTool(agent=tarot_agent)],
)
