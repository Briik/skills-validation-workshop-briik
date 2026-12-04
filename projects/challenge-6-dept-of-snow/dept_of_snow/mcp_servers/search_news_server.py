"""Alaska Weather & News: an MCP server that searches the live web for storm conditions.

    search_alaska_weather_and_news   current forecasts, warnings, avalanche and road news, with sources

Behind the tool is one Gemini call with Google Search grounding (Vertex AI, google-genai
SDK). Gemini runs the searches, reads the results and writes a short dated summary; the
tool returns that summary with the source titles and links and the queries Gemini ran.

Why wrap search in an MCP server? It shows that an MCP tool can hide any backend, even
another model, behind a plain function the agent calls like the others. The agents also
have Google Search directly (tools/search_agent_tool.py); this server is the narrower,
Alaska-focused feed.

Billable: each call is one Gemini request plus Google Search grounding.

Env: GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION (global: Search grounding is served
there), GEMINI_MODEL. Auth: Application Default Credentials.

    uv run python dept_of_snow/mcp_servers/search_news_server.py   # waits for an MCP client
"""

import os

from google import genai
from google.genai import types
from mcp.server.mcpserver import MCPServer

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

# The lab's retry rule for 429 (quota) errors: up to 11 attempts, backing off 0.01 s,
# 0.02 s, 0.04 s ... capped at 1 s.
RETRY = types.HttpRetryOptions(
    attempts=11, initial_delay=0.01, exp_base=2, max_delay=1.0, jitter=0, http_status_codes=[429]
)

INSTRUCTIONS = """You research current winter road and weather conditions in Alaska for a
highway department's storm desk. Search the web, then answer in at most 150 words:
- Lead with what matters for roads: warnings, wind, snowfall, visibility, avalanche danger, closures.
- Give dates and times for every fact; say plainly if you found nothing current (last 48 hours).
- Prefer official sources: National Weather Service (weather.gov), Chugach Avalanche Center,
  Alaska 511, Alaska DOT&PF, then local news.
- Report only what the sources say. No advice and no speculation."""

mcp = MCPServer(
    name="alaska-weather-news",
    instructions="Live web search for current Alaska weather, avalanche and road news, with sources.",
)

client = None  # created on first use, so the server starts even before credentials are checked


def get_client() -> genai.Client:
    global client
    if client is None:
        client = genai.Client(
            vertexai=True,
            project=os.getenv("GOOGLE_CLOUD_PROJECT"),
            location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
            http_options=types.HttpOptions(retry_options=RETRY),
        )
    return client


@mcp.tool()
async def search_alaska_weather_and_news(query: str, region: str = "Southcentral Alaska") -> dict:
    """Search the live web for current Alaska weather forecasts, storm and avalanche warnings, and road news.

    Use it for real-world conditions that ADS's own systems don't hold: National Weather
    Service warnings, the avalanche forecast, news of crashes or closures. Returns a short
    dated summary plus the sources (title and link) and the searches run.

    query: what to look for, e.g. "winter storm warning Turnagain Arm wind".
    region: where, e.g. "Anchorage", "Mat-Su Valley", "Kenai Peninsula", "Turnagain Pass".
    """
    prompt = f"Region: {region}, Alaska.\nQuestion: {query}"
    try:
        response = await get_client().aio.models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=INSTRUCTIONS,
                tools=[types.Tool(google_search=types.GoogleSearch())],
                temperature=0.2,
            ),
        )
    except Exception as exc:  # report any API or auth failure to the agent instead of crashing
        return {"status": "error", "message": f"Search failed: {exc}"}

    metadata = response.candidates[0].grounding_metadata if response.candidates else None
    sources, seen = [], set()
    for chunk in (metadata.grounding_chunks or []) if metadata else []:
        if chunk.web and chunk.web.uri not in seen:
            seen.add(chunk.web.uri)
            sources.append({"title": chunk.web.title, "url": chunk.web.uri})

    return {
        "status": "ok",
        "summary": response.text or "No answer.",
        "sources": sources,
        "search_queries": list(metadata.web_search_queries or []) if metadata else [],
        "note": "From live web search; verify against ADS RWIS readings before acting.",
    }


if __name__ == "__main__":
    mcp.run()  # stdio transport: the ADK agent is the client
