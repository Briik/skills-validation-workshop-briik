"""Send prompts to the storm-response agents and print who did what: transfers, tool calls, answers.

    uv run python scripts/smoke_test.py "Is Turnagain Pass safe to keep open?"
    uv run python scripts/smoke_test.py "first prompt" "follow-up in the same session" ...

Each run is one session; several prompts are consecutive turns. Billable: Gemini calls,
RAG retrieval and Search grounding.
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # import dept_of_snow from the project root

from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from dept_of_snow.agent import app  # noqa: E402


def short(value, limit=160) -> str:
    text = json.dumps(value, default=str) if not isinstance(value, str) else value
    return text if len(text) <= limit else text[:limit] + " ..."


async def main(prompts: list[str]) -> None:
    runner = InMemoryRunner(app=app)
    session = await runner.session_service.create_session(app_name=app.name, user_id="operator")
    try:
        for prompt in prompts:
            print(f"\n=== OPERATOR: {prompt}")
            message = types.Content(role="user", parts=[types.Part(text=prompt)])
            async for event in runner.run_async(user_id="operator", session_id=session.id, new_message=message):
                for part in (event.content.parts if event.content else None) or []:
                    if part.function_call:
                        print(f"  [{event.author}] -> {part.function_call.name}({short(part.function_call.args)})")
                    elif part.function_response:
                        print(f"  [{event.author}] <- {part.function_response.name}: {short(part.function_response.response)}")
                    elif part.text and not part.thought:
                        print(f"\n[{event.author}]:\n{part.text.strip()}\n")
    finally:
        await runner.close()  # also stops the MCP server processes


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["What can you do?"]))
