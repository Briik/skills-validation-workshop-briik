"""The weather and news search tool: one live Gemini + Google Search call (billable).

    uv run pytest -m integration
"""

import pytest

import search_news_server as search


@pytest.mark.integration
async def test_search_returns_summary_and_sources():
    result = await search.search_alaska_weather_and_news("current winter weather forecast and warnings", "Anchorage")
    assert result["status"] == "ok", result
    assert len(result["summary"]) > 50
    assert result["sources"], "expected grounding sources"
    assert result["search_queries"]
