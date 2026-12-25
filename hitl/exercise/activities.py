"""Activities: the only code that touches production.

Production here is a pretend system the game runs at PRODUCTION_URL. A change
really changes it, and a service that is offline really fails.
"""

import os

import httpx
from temporalio import activity

from llm import call_model
from shared import Change

PRODUCTION_URL = os.environ.get("PRODUCTION_URL", "http://127.0.0.1:8080/api/production")


async def post(path: str, body: dict) -> str:
    async with httpx.AsyncClient(timeout=10) as http:
        response = await http.post(f"{PRODUCTION_URL}/{path}", json=body)
        response.raise_for_status()
        return response.json()["result"]


@activity.defn
async def apply_change(change: Change) -> str:
    """Make the change. Raises if the target is unreachable, so Temporal retries it."""
    return await post("change", {"action": change.action, "target": change.target, "args": change.args,
                                 "key": change.key})


@activity.defn
async def page_manager(change: Change) -> str:
    """Nobody answered in time: page the manager."""
    return await post("page", {"summary": change.summary})


@activity.defn
async def check_status(service: str) -> str:
    """Read-only: how a service is doing. Needs no approval."""
    async with httpx.AsyncClient(timeout=10) as http:
        response = await http.get(f"{PRODUCTION_URL}/status/{service}")
        response.raise_for_status()
        return response.json()["result"]


@activity.defn
async def ask_model(messages: list[dict]) -> dict:
    """One question to the LLM provider. It raises when the provider fails, so Temporal retries it."""
    return await call_model(messages)
