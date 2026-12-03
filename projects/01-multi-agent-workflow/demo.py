"""Terminal demo: chat with the cloud_architect workflow, including the human-review step.

Usage:
    uv run python demo.py "How should I host a Django app on Google Cloud?"
"""

import asyncio
import sys

from google.adk.runners import InMemoryRunner
from google.genai import types

from cloud_architect.agent import root_agent

APP, USER = "cloud_architect", "lab-user"


async def run_turn(runner, session_id, message: types.Content) -> str | None:
    """Run the workflow until it finishes or pauses. Returns the pause id, if any."""
    interrupt_id = None
    async for event in runner.run_async(user_id=USER, session_id=session_id, new_message=message):
        for part in event.content.parts if event.content else []:
            if part.text:
                print(f"\n--- {event.author} ---\n{part.text}")
            # A RequestInput node shows up as a special function call.
            if part.function_call and part.function_call.name == "adk_request_input":
                interrupt_id = part.function_call.id
                print(f"\n--- {event.author} asks ---\n{part.function_call.args['message']}")
    return interrupt_id


async def main(prompt: str) -> None:
    runner = InMemoryRunner(agent=root_agent, app_name=APP)
    session = await runner.session_service.create_session(app_name=APP, user_id=USER)

    first = types.Content(role="user", parts=[types.Part(text=prompt)])
    interrupt_id = await run_turn(runner, session.id, first)

    # While the workflow is paused, answer it with a function response to that pause.
    while interrupt_id:
        reply = input("\nYour reply> ")
        answer = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=interrupt_id, name="adk_request_input", response={"result": reply}
                    )
                )
            ],
        )
        interrupt_id = await run_turn(runner, session.id, answer)

    # Show the shared session state every agent read from and wrote to.
    session = await runner.session_service.get_session(app_name=APP, user_id=USER, session_id=session.id)
    print("\n=== Session state keys ===")
    for key, value in session.state.items():
        print(f"{key}: {str(value)[:80]!r}")


if __name__ == "__main__":
    asyncio.run(main(" ".join(sys.argv[1:]) or input("Your request> ")))
