"""road_status_agent: judges road conditions against ADS thresholds and recommends closures."""

from google.adk.agents import Agent

from ..config import GENERATION, gemini
from ..prompts import ROAD_STATUS_INSTRUCTION
from ..tools.mcp_toolsets import ads_backend_for, alaska_weather_news, osrm_routing
from ..tools.policy_agent_tool import create_policy_agent_tool
from ..tools.search_agent_tool import create_search_agent_tool


def create_road_status_agent() -> Agent:
    return Agent(
        name="road_status_agent",
        model=gemini(),
        description=(
            "Road conditions: corridor status and RWIS weather readings, live weather and news, "
            "closure and advisory recommendations against ADS thresholds, recording closures."
        ),
        instruction=ROAD_STATUS_INSTRUCTION,
        tools=[
            ads_backend_for("road_status_agent"),  # corridors, RWIS readings, incidents, closure records (MCP)
            osrm_routing,  # travel distance and time (MCP)
            alaska_weather_news,  # live Alaska weather and news (MCP)
            create_search_agent_tool(),  # google_search_agent
            create_policy_agent_tool(),  # ads_policy_rag
        ],
        generate_content_config=GENERATION,
    )
