"""field_dispatch_agent: chooses and dispatches snowplow units."""

from google.adk.agents import Agent

from ..config import GENERATION, gemini
from ..prompts import FIELD_DISPATCH_INSTRUCTION
from ..tools.mcp_toolsets import ads_backend_for, osrm_routing
from ..tools.policy_agent_tool import create_policy_agent_tool


def create_field_dispatch_agent() -> Agent:
    return Agent(
        name="field_dispatch_agent",
        model=gemini(),
        description=(
            "Snowplow fleet: chooses the right unit by road travel time, operator hours and material, "
            "dispatches it to an incident or corridor, gives ETAs and checks salt and sand inventory."
        ),
        instruction=FIELD_DISPATCH_INSTRUCTION,
        tools=[
            ads_backend_for("field_dispatch_agent"),  # fleet, incidents, corridors, inventory, dispatch (MCP)
            osrm_routing,  # road travel times (MCP)
            create_policy_agent_tool(),  # ads_policy_rag
        ],
        generate_content_config=GENERATION,
    )
