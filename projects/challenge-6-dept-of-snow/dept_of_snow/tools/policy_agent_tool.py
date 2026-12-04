"""ads_policy_rag: the policy lookup every specialist calls, as an agent wrapped in an AgentTool.

Why not give each specialist the RAG tool directly? With a Gemini model, VertexAiRagRetrieval
is a built-in tool: Gemini runs the retrieval itself (grounding), like Google Search. ADK
doesn't allow built-in tools inside a sub-agent, or beside other tools. So the retrieval
lives on its own small agent, and AgentTool turns that agent into an ordinary tool the
specialists call with a question.
"""

from google.adk.agents import Agent
from google.adk.tools import AgentTool

from ..config import GENERATION, gemini
from .rag_tool import ads_policy_retrieval

POLICY_INSTRUCTION = """You answer questions about Alaska Department of Snow (ADS) policy,
using only the retrieved ADS documents: ADS-OPS-101 (plow dispatch SOP), ADS-OPS-204 (road
closure thresholds) and ADS-PIO-310 (public communications playbook).
- Read every retrieved passage before answering; the key rule is not always in the first one.
- Quote the exact numbers, conditions and template wording.
- Cite the document ID and section for each rule, e.g. (ADS-OPS-204 §3).
- If the documents don't cover the question, say so. Never fill gaps from general knowledge."""


def create_policy_agent_tool() -> AgentTool:
    """A fresh tool for each specialist (an agent can belong to only one parent)."""
    policy_agent = Agent(
        name="ads_policy_rag",  # AgentTool uses the agent's name as the tool name
        model=gemini(),
        description=(
            "Look up ADS policy: closure and advisory thresholds, plow priority tiers, unit selection, "
            "operator hours, de-icer and salmon-stream rules, 511 bulletin templates, approved terms, "
            "approvals and languages. Ask a specific question."
        ),
        instruction=POLICY_INSTRUCTION,
        tools=[ads_policy_retrieval()],
        generate_content_config=GENERATION,
    )
    return AgentTool(agent=policy_agent)
