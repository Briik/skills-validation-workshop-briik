"""Each MCP server, started the way the agent starts it: a child process speaking MCP over stdio."""

import json
import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from project_paths import SERVERS_DIR

EXPECTED_TOOLS = {
    "osrm_server.py": {"calculate_plow_route", "snap_to_road_network", "compute_dispatch_matrix"},
    "ads_backend_server.py": {
        "list_corridors", "get_corridor_status", "update_road_closure_status", "list_active_incidents",
        "list_plow_units", "dispatch_plow_unit", "get_salt_sand_inventory", "publish_511_bulletin",
    },
    "search_news_server.py": {"search_alaska_weather_and_news"},
}


def server_params(script: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable, args=[str(SERVERS_DIR / script)], env={**os.environ, "ADK_EVAL_MODE": "true"}
    )


@pytest.mark.parametrize("script", EXPECTED_TOOLS)
async def test_server_lists_its_tools(script):
    async with stdio_client(server_params(script)) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == EXPECTED_TOOLS[script]
        assert all(t.description for t in tools.tools)


async def test_backend_tool_call_over_stdio():
    async with stdio_client(server_params("ads_backend_server.py")) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool(
            "dispatch_plow_unit",
            {"unit_id": "WS-21", "corridor_id": "PRK-035-052", "priority_tier": 1,
             "plow_blade_config": "front + wing", "estimated_travel_minutes": 1},
        )
        payload = result.structured_content or json.loads(result.content[0].text)
        assert payload["status"] == "rejected"
