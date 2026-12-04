"""public_comms_agent: drafts 511 bulletins, social posts and press releases."""

from google.adk.agents import Agent

from ..config import GENERATION, gemini
from ..prompts import PUBLIC_COMMS_INSTRUCTION
from ..tools.mcp_toolsets import ads_backend_for, alaska_weather_news
from ..tools.policy_agent_tool import create_policy_agent_tool
from ..tools.search_agent_tool import create_search_agent_tool


def create_public_comms_agent() -> Agent:
    return Agent(
        name="public_comms_agent",
        model=gemini(),
        description=(
            "Public messages: drafts 511 bulletins, social media posts and press releases in ADS "
            "templates and terms, and publishes a bulletin once the operator confirms approval."
        ),
        instruction=PUBLIC_COMMS_INSTRUCTION,
        tools=[
            ads_backend_for("public_comms_agent"),  # corridors, incidents, 511 bulletins (MCP)
            alaska_weather_news,  # live Alaska weather and news (MCP)
            create_search_agent_tool(),  # google_search_agent
            create_policy_agent_tool(),  # ads_policy_rag
        ],
        generate_content_config=GENERATION,
    )
