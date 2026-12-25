"""The LLM provider: one HTTP call to an OpenAI-compatible chat completions API.

LLM_URL is the provider. In the Lab it is a pretend one that Mission Control runs: it
answers like a model that knows the ops runbook, and you can make it fail on purpose.
"""

import os

from openai import AsyncOpenAI

LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8080/api/llm/v1")
MODEL = os.environ.get("LLM_MODEL", "ops-model")

INSTRUCTIONS = """You are the ops agent for a small online shop. Production has these services:
payments-api, search, orders-db (with replica-2) and price-cache.
Fix what the user reports with your tools, one tool at a time, until nothing is broken.
Then reply in one or two short sentences. Never invent results."""


def tool(name: str, description: str, **params: str) -> dict:
    """One tool, described the way the chat completions API wants it."""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "required": list(params),
                       "properties": {p: {"type": kind} for p, kind in params.items()}}}}


TOOLS = [
    tool("check", "Read how a service is doing. Changes nothing.", service="string"),
    tool("restart_service", "Restart a crashing service.", service="string"),
    tool("scale_service", "Scale a slow service to more replicas.", service="string", replicas="integer"),
    tool("rollback_database", "Roll a database back to a snapshot.", database="string", snapshot="string"),
    tool("flush_cache", "Flush a cache that serves stale data.", cache="string"),
    tool("resync_replica", "Resync a database replica that has fallen behind.", replica="string"),
]

# max_retries=0: this client would quietly retry twice by itself. Here every failure reaches
# your code, so you can see what the provider really does.
# timeout: the Lab's provider answers at once, so one second without an answer is a failure.
# A real model needs far longer: set LLM_TIMEOUT for one.
client = AsyncOpenAI(base_url=LLM_URL, api_key=os.environ.get("LLM_API_KEY", "lab"), max_retries=0,
                     timeout=float(os.environ.get("LLM_TIMEOUT", "1")))


async def call_model(messages: list[dict]) -> dict:
    """Ask the model what to do next.

    Returns its message as a dict: {"role": "assistant", "content": "..."} when it answers in
    words, or {"role": "assistant", "tool_calls": [...]} when it wants tools run.
    Raises an openai.APIError when the provider fails: a rate limit, a server error, a timeout.
    """
    response = await client.chat.completions.create(
        model=MODEL, messages=[{"role": "system", "content": INSTRUCTIONS}, *messages], tools=TOOLS)
    return response.choices[0].message.model_dump(exclude_none=True)
