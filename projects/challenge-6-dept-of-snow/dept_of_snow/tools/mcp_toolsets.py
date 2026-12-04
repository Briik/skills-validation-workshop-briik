"""The three MCP servers, connected to the agents as ADK McpToolsets over stdio.

Each McpToolset starts its server as a child process (the same Python that runs the
agent, plus the script's absolute path) and talks MCP to it over stdin/stdout. The
process starts on first use and lives as long as the agent app.

One toolset per server, shared by the agents that need it, so there is one process per
server. That matters for the ADS backend: its state lives in memory, so a road closure
recorded by road_status_agent must be visible to public_comms_agent in the same process.
Each agent still sees only the backend tools it needs, through a ToolSubset view.

Servers are started by file path rather than `python -m dept_of_snow.mcp_servers...`,
so they don't need the package to be importable wherever the agent runs.
"""

import os
import sys

from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.base_toolset import BaseToolset
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

from ..config import PACKAGE_DIR

SERVERS_DIR = PACKAGE_DIR / "mcp_servers"


def stdio_toolset(script: str, timeout: float) -> McpToolset:
    """A toolset that runs mcp_servers/<script> as a child process."""
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=[str(SERVERS_DIR / script)],
                env={**os.environ},  # pass project, location, model, OSRM_BASE_URL, ADK_EVAL_MODE ...
            ),
            timeout=timeout,  # seconds to wait for each MCP request, tool calls included
        ),
    )


# Which ADS backend tools each specialist sees.
BACKEND_TOOLS_BY_AGENT = {
    "field_dispatch_agent": {
        "list_plow_units", "dispatch_plow_unit", "get_salt_sand_inventory",
        "list_active_incidents", "list_corridors", "get_corridor_status",
    },
    "road_status_agent": {
        "list_corridors", "get_corridor_status", "update_road_closure_status", "list_active_incidents",
    },
    "public_comms_agent": {
        "list_corridors", "get_corridor_status", "list_active_incidents", "publish_511_bulletin",
    },
}


class ToolSubset(BaseToolset):
    """A view of a shared toolset that shows an agent only the named tools.

    Why not McpToolset's own tool_filter? It is per toolset, and we share one toolset (one
    process). A filter function could check the calling agent's name, but after an
    agent-to-agent transfer ADK 2.16 still reports the previous agent's name to it.
    A fixed list per agent is simpler and always right.
    """

    def __init__(self, toolset: BaseToolset, tool_names: set[str]):
        super().__init__()
        self.toolset, self.tool_names = toolset, tool_names

    async def get_tools(self, readonly_context: ReadonlyContext | None = None) -> list[BaseTool]:
        return [tool for tool in await self.toolset.get_tools(readonly_context) if tool.name in self.tool_names]

    async def close(self) -> None:
        await self.toolset.close()  # McpToolset.close() is safe to call more than once


def ads_backend_for(agent_name: str) -> ToolSubset:
    """The ADS backend tools one specialist may use, from the shared backend process."""
    return ToolSubset(ads_backend, BACKEND_TOOLS_BY_AGENT[agent_name])


# The shared toolsets. The search server makes a Gemini call with Google Search
# (about 10-40 s), so it gets a longer timeout than the others.
ads_backend = stdio_toolset("ads_backend_server.py", timeout=15)
osrm_routing = stdio_toolset("osrm_server.py", timeout=30)
alaska_weather_news = stdio_toolset("search_news_server.py", timeout=90)
