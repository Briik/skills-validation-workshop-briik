"""google_search_agent: ADK's built-in Google Search, wrapped in an AgentTool.

google_search is a built-in (Gemini searches and grounds its answer itself), so like the
RAG tool it must sit alone on its own agent. propagate_grounding_metadata keeps the
search sources available to the calling agent.
"""

from google.adk.agents import Agent
from google.adk.tools import AgentTool, google_search

from ..config import GENERATION, gemini

SEARCH_INSTRUCTION = """Answer with Google Search. Give dates and times for every fact and
name your sources. Prefer official sources (weather.gov, Alaska 511, Alaska DOT&PF, Chugach
Avalanche Center). Report only what the sources say; if you find nothing current, say so."""


def create_search_agent_tool() -> AgentTool:
    search_agent = Agent(
        name="google_search_agent",
        model=gemini(),
        description="Search the web with Google Search for any current public fact, with sources.",
        instruction=SEARCH_INSTRUCTION,
        tools=[google_search],
        generate_content_config=GENERATION,
    )
    return AgentTool(agent=search_agent, propagate_grounding_metadata=True)
