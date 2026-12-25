"""The wiring between agent.py and Mission Control's chat. Nothing to change here.

It waits for your next chat message, hands the conversation to run_agent, and sends the
answer back. Everything the agent knows is the `messages` list in this process.
"""

import os
from collections.abc import Awaitable, Callable

import httpx

GAME_URL = os.environ.get("AGENT_GAME_URL", "http://127.0.0.1:8080/api/agent")


def unfinished(messages: list[dict]) -> bool:
    """The agent stopped in the middle of an incident: the last word is not its own answer."""
    return bool(messages) and (messages[-1]["role"] != "assistant" or bool(messages[-1].get("tool_calls")))


async def serve(run_agent: Callable[[list[dict]], Awaitable[str]],
                checkpoint: Callable[[list[dict]], None],
                restore: Callable[[], list[dict]]) -> None:
    async with httpx.AsyncClient(base_url=GAME_URL, timeout=40) as game:
        messages = restore()
        resuming = unfinished(messages)
        gen = (await game.post("/started", json={"remembered": len(messages), "resuming": resuming})).json()["gen"]
        print("Agent ready.", flush=True)
        while True:
            if not resuming:
                waiting = await game.get("/next", params={"gen": gen})
                if waiting.status_code != 200:
                    continue
                messages.append({"role": "user", "content": waiting.json()["text"]})
                checkpoint(messages)
            resuming = False
            # No try/except: if this raises, the process dies, like any script would.
            answer = await run_agent(messages)
            await game.post("/reply", json={"text": answer})
