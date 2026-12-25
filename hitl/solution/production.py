"""The agent's tools: what each one does to production.

Production is a pretend system Mission Control runs at PRODUCTION_URL. A change really
changes it, and takes a few seconds.
"""

import json
import os

import httpx

from shared import Change

PRODUCTION_URL = os.environ.get("PRODUCTION_URL", "http://127.0.0.1:8080/api/production")


def to_change(call: dict, key: str = "") -> Change | None:
    """The change to production a tool call asks for. None for `check`, which changes nothing."""
    name, a = call["function"]["name"], json.loads(call["function"]["arguments"] or "{}")
    if name == "restart_service":
        return Change("restart", a["service"], f"Restart {a['service']}", key=key)
    if name == "scale_service":
        return Change("scale", a["service"], f"Scale {a['service']} to {a['replicas']} replicas",
                      args={"replicas": a["replicas"]}, key=key)
    if name == "rollback_database":
        return Change("rollback", a["database"], f"Roll back {a['database']} to {a['snapshot']}",
                      blast_radius="high", args={"snapshot": a["snapshot"]}, key=key)
    if name == "flush_cache":
        return Change("flush", a["cache"], f"Flush {a['cache']}", key=key)
    if name == "resync_replica":
        return Change("resync", a["replica"], f"Resync {a['replica']}", key=key)
    return None


async def run_tool(call: dict) -> str:
    """Run one tool call the model asked for, and return what happened."""
    change = to_change(call)
    async with httpx.AsyncClient(timeout=30) as http:
        if change is None:
            service = json.loads(call["function"]["arguments"] or "{}").get("service", "")
            response = await http.get(f"{PRODUCTION_URL}/status/{service}")
        else:
            response = await http.post(f"{PRODUCTION_URL}/change", json={
                "action": change.action, "target": change.target, "args": change.args})
        response.raise_for_status()
        return response.json()["result"]


def tool_message(call: dict, result: str) -> dict:
    """A tool's result, as the message the model reads next."""
    return {"role": "tool", "tool_call_id": call["id"], "content": result}
