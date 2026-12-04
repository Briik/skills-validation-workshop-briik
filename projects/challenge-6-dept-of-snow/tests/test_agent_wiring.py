"""The agent tree is wired as designed: no model calls (the MCP servers do start locally)."""

import pytest

from dept_of_snow.agent import app, root_agent
from dept_of_snow.config import RETRY
from dept_of_snow.tools.mcp_toolsets import BACKEND_TOOLS_BY_AGENT, ToolSubset, ads_backend


def all_agents(agent):
    yield agent
    for tool in agent.tools:
        if hasattr(tool, "agent"):  # AgentTool
            yield from all_agents(tool.agent)
    for sub in agent.sub_agents:
        yield from all_agents(sub)


def tool_names(agent):
    return {getattr(t, "name", type(t).__name__) for t in agent.tools}


def test_root_routes_to_three_specialists():
    assert app.name == "dept_of_snow"
    assert root_agent.name == "ads_storm_coordinator"
    assert [a.name for a in root_agent.sub_agents] == ["field_dispatch_agent", "road_status_agent", "public_comms_agent"]
    assert root_agent.tools == []


def test_specialist_tools():
    agents = {a.name: a for a in root_agent.sub_agents}
    assert tool_names(agents["field_dispatch_agent"]) == {"ToolSubset", "McpToolset", "ads_policy_rag"}
    assert tool_names(agents["road_status_agent"]) == {"ToolSubset", "McpToolset", "google_search_agent", "ads_policy_rag"}
    assert tool_names(agents["public_comms_agent"]) == {"ToolSubset", "McpToolset", "google_search_agent", "ads_policy_rag"}


def test_every_model_has_the_lab_retry_rule():
    for agent in all_agents(root_agent):
        assert agent.model.retry_options == RETRY, agent.name


def test_builtin_tools_sit_alone_on_their_own_agent():
    for agent in all_agents(root_agent):
        if agent.name in ("ads_policy_rag", "google_search_agent"):
            assert len(agent.tools) == 1 and not agent.sub_agents


def test_policy_retrieval_settings():
    policy_agent = next(a for a in all_agents(root_agent) if a.name == "ads_policy_rag")
    store = policy_agent.tools[0].vertex_rag_store
    assert store.similarity_top_k == 5
    assert store.vector_distance_threshold == 0.5
    assert store.rag_resources and not store.rag_corpora  # rag_corpora is silently ignored by Vertex AI


def test_instructions_have_no_state_placeholders():
    for agent in all_agents(root_agent):
        assert "{" not in agent.instruction, f"{agent.name}: braces are read as session-state keys"


async def test_each_agent_sees_only_its_backend_tools_from_one_shared_process():
    try:
        for agent in root_agent.sub_agents:
            subsets = [t for t in agent.tools if isinstance(t, ToolSubset)]
            assert len(subsets) == 1 and subsets[0].toolset is ads_backend, agent.name
            tools = await subsets[0].get_tools()
            assert {t.name for t in tools} == BACKEND_TOOLS_BY_AGENT[agent.name]
    finally:
        await ads_backend.close()  # stop the server process this test started
