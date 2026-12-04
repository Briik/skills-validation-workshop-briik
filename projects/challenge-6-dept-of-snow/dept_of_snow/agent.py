"""Alaska Department of Snow storm response: the root coordinator and its three specialists.

    ads_storm_coordinator             routes each request (sub_agents = LLM-driven transfer)
    ├── field_dispatch_agent          plows: ADS backend + OSRM routing (MCP) + ads_policy_rag
    ├── road_status_agent             roads: ADS backend + OSRM + weather/news (MCP), Google Search, ads_policy_rag
    └── public_comms_agent            511 and press: ADS backend + weather/news (MCP), Google Search, ads_policy_rag

The coordinator transfers the conversation to a specialist, chosen by the specialists'
descriptions. The specialist then talks to the operator directly and can hand over to a
peer or back to the coordinator.

Run it:  uv run adk web     (pick dept_of_snow)
         uv run adk run dept_of_snow
"""

from google.adk.agents import Agent
from google.adk.apps import App

from .config import GENERATION, gemini
from .prompts import COORDINATOR_INSTRUCTION
from .sub_agents.field_dispatch import create_field_dispatch_agent
from .sub_agents.public_comms import create_public_comms_agent
from .sub_agents.road_status import create_road_status_agent

root_agent = Agent(
    name="ads_storm_coordinator",
    model=gemini(),
    description="Alaska Department of Snow storm coordinator: routes operator requests to specialists.",
    instruction=COORDINATOR_INSTRUCTION,
    sub_agents=[
        create_field_dispatch_agent(),
        create_road_status_agent(),
        create_public_comms_agent(),
    ],
    generate_content_config=GENERATION,
)

app = App(root_agent=root_agent, name="dept_of_snow")
