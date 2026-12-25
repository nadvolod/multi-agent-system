"""The ops agent in plain Python: one process, one loop, nothing underneath it.

    python agent.py

Mission 1 writes the step that makes it an agent. Missions 3 and 4 add, by hand, what it
needs to survive a failing LLM provider and a crash: a retry and a progress file.
"""

import asyncio
import json
import os
from pathlib import Path

import openai

from llm import call_model
from production import run_tool, tool_message
from service import serve

# Where the agent keeps its progress, from Mission 4 on.
PROGRESS = Path(os.environ.get("AGENT_PROGRESS", "progress.json"))


async def run_agent(messages: list[dict]) -> str:
    """The agent loop: take steps until the model answers in words instead of asking for a tool."""
    while True:
        answer = await step(messages)
        checkpoint(messages)
        if answer is not None:
            return answer


async def step(messages: list[dict]) -> str | None:
    """One step. Returns the model's answer, or None when it ran tools and must go again."""
    # TODO 1 start
    # Ask the model with ask_model(messages) and add its reply to messages. If the reply has
    # no "tool_calls", return its "content". Otherwise run each call with run_tool(call), add
    # tool_message(call, result) to messages, and return None.
    reply = await ask_model(messages)
    messages.append(reply)
    if not reply.get("tool_calls"):
        return reply["content"]
    for call in reply["tool_calls"]:
        result = await run_tool(call)
        messages.append(tool_message(call, result))
    return None
    # TODO 1 end


async def ask_model(messages: list[dict]) -> dict:
    """One question to the LLM provider."""
    # TODO 3 start
    # The provider fails now and then with an openai.APIError. Try call_model up to 5 times,
    # sleeping 0.2 s, 0.4 s, 0.8 s and 1.6 s (asyncio.sleep) between tries. Let the 5th error out.
    for attempt in range(4):
        try:
            return await call_model(messages)
        except openai.APIError:
            await asyncio.sleep(0.2 * 2**attempt)
    return await call_model(messages)
    # TODO 3 end


# TODO 4 start
# Keep the conversation in the PROGRESS file. checkpoint() writes messages there as JSON after
# every step. restore() reads them back when the agent starts, or returns [] if there is no file.
def checkpoint(messages: list[dict]) -> None:
    PROGRESS.write_text(json.dumps(messages))


def restore() -> list[dict]:
    return json.loads(PROGRESS.read_text()) if PROGRESS.exists() else []
# TODO 4 end


if __name__ == "__main__":
    asyncio.run(serve(run_agent, checkpoint, restore))
