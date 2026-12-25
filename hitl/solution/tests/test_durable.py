"""Mission 5: the agent on Temporal, in durable.py.

Production and the model are faked by Activities with the same names, so the test needs
no game server. The model fails on its first call, the way the Lab's provider does.
"""

import asyncio
import json
import uuid

import pytest
from temporalio import activity
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from codec import data_converter
from durable import DurableAgent
from shared import Change, IncidentInput
from worker import plugin

BAD_DEPLOY = "A bad deploy broke payments-api, search and price-cache. Fix all three."
PLAN = [("restart_service", {"service": "payments-api"}),
        ("scale_service", {"service": "search", "replicas": 12}),
        ("flush_cache", {"cache": "price-cache"})]


class Fake:
    def __init__(self) -> None:
        self.changes: list[Change] = []
        self.model_calls = 0


FAKE = Fake()


@activity.defn(name="ask_model")
async def fake_model(messages: list[dict]) -> dict:
    FAKE.model_calls += 1
    if activity.info().attempt == 1 and not any(m.get("role") == "tool" for m in messages):
        raise ApplicationError("Error code: 429 - rate limit")  # the first call of an incident fails once
    done = sum(1 for m in messages if m.get("role") == "tool")
    if done < len(PLAN):
        name, args = PLAN[done]
        return {"role": "assistant", "tool_calls": [
            {"id": f"call-{done}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    return {"role": "assistant", "content": "All three are fixed."}


@activity.defn(name="apply_change")
async def fake_apply(change: Change) -> str:
    FAKE.changes.append(change)
    return f"{change.summary}: done"


@activity.defn(name="check_status")
async def fake_status(service: str) -> str:
    return f"{service}: ok"


@pytest.mark.durable
async def test_every_change_runs_as_an_activity(env):
    client = await Client.connect(env.client.service_client.config.target_host,
                                  data_converter=data_converter(), plugins=[plugin()])
    tq, before = str(uuid.uuid4()), len(FAKE.changes)
    async with Worker(client, task_queue=tq, workflows=[DurableAgent],
                      activities=[fake_model, fake_apply, fake_status]):
        handle = await client.start_workflow(DurableAgent.run, IncidentInput(), id=f"incident-{uuid.uuid4().hex[:8]}",
                                             task_queue=tq)
        await handle.execute_update(DurableAgent.send, BAD_DEPLOY)
        view: dict = {}
        for _ in range(200):
            view = await handle.query(DurableAgent.view)
            if not view["thinking"] and any(m.get("kind") == "reply" for m in view["messages"]):
                break
            await asyncio.sleep(0.05)
        made = FAKE.changes[before:]
        assert made, (
            "The agent finished without changing production. In durable.py, TODO 5: run apply_change "
            "with workflow.execute_activity(apply_change, change, start_to_close_timeout=...).")
        assert [c.action for c in made] == ["restart", "scale", "flush"], (
            f"Production got {[c.action for c in made]}, not restart, scale, flush. In durable.py, TODO 5: "
            "pass change to apply_change and return its result.")
        assert all(c.key for c in made), "Each change needs its key. In durable.py, TODO 5: pass change as it is."
        assert any("All three" in m["content"] for m in view["messages"]), (
            "The agent never gave its final answer. In durable.py, TODO 5: return the Activity's result.")
        scheduled = [e async for e in handle.fetch_history_events()
                     if e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED
                     and e.activity_task_scheduled_event_attributes.activity_type.name == "apply_change"]
        assert len(scheduled) == 3, "In durable.py, TODO 5: each change must be one apply_change Activity."
        await handle.terminate("test over")
