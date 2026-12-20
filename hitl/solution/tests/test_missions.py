"""One test group per Mission, selected by marker (ADR 0002).

These tests are the game's Deploy gate. A failing assertion's message is what the
learner sees as HQ's radio line, so each one names the file and the TODO.

Production is faked here by Activities with the same names, so the tests need no
game server. The model is the scripted one: same tools, no API key, even in a
sandbox where the game itself talks to a real LLM.
"""

import asyncio
import os
import re
import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
import pytest_asyncio
from temporalio import activity
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowHandle
from temporalio.exceptions import ApplicationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from codec import data_converter
from shared import Change, Decision, IncidentInput
os.environ["AGENT_MODEL"] = "scripted"
from worker import plugin  # noqa: E402
from workflow import IncidentAgent

# A low threshold so Temporal suggests continue-as-new after a short chat.
CAN_EVENTS = 40


class Production:
    """The fake production the test Activities change."""

    def __init__(self) -> None:
        self.changes: list[Change] = []
        self.pages: list[str] = []
        self.down: set[str] = set()
        self.attempts = 0  # changes tried while their target was down


PROD = Production()


@activity.defn(name="apply_change")
async def fake_apply(change: Change) -> str:
    if change.target in PROD.down:
        PROD.attempts += 1
        # Not retried: the agent asks at once, so the test takes no backoff time.
        raise ApplicationError(f"{change.target} is unreachable", non_retryable=True)
    PROD.changes.append(change)
    return f"{change.summary}: done"


@activity.defn(name="page_manager")
async def fake_page(change: Change) -> str:
    PROD.pages.append(change.summary)
    return "paged"


@activity.defn(name="check_status")
async def fake_status(service: str) -> str:
    return f"{service}: replica-2 is 41 s behind"


@pytest_asyncio.fixture(scope="session")
async def env():
    # The game's Deploy keeps a dev server running with the same dynamic config, so
    # its tests skip the start-up.
    if address := os.environ.get("TEMPORAL_TEST_ADDRESS"):
        yield WorkflowEnvironment.from_client(await Client.connect(address))
        return
    async with await WorkflowEnvironment.start_local(
        dev_server_extra_args=["--dynamic-config-value", f"limit.historyCount.suggestContinueAsNew={CAN_EVENTS}"],
    ) as env:
        yield env


async def connect(env: WorkflowEnvironment) -> Client:
    return await Client.connect(env.client.service_client.config.target_host,
                                data_converter=data_converter(), plugins=[plugin()])


def worker(client: Client, task_queue: str) -> Worker:
    return Worker(client, task_queue=task_queue, workflows=[IncidentAgent],
                  activities=[fake_apply, fake_page, fake_status])


async def crashed(handle: WorkflowHandle) -> str | None:
    """Why the agent's Workflow Task keeps failing, if it does: the learner's error, where it happened."""
    raw = (await handle.describe()).raw_description
    if not raw.HasField("pending_workflow_task") or raw.pending_workflow_task.attempt < 2:
        return None
    failure = None
    async for event in handle.fetch_history_events():
        if event.event_type == EventType.EVENT_TYPE_WORKFLOW_TASK_FAILED:
            failure = event.workflow_task_failed_event_attributes.failure
    if failure is None:
        return None
    kind = failure.application_failure_info.type or "Error"
    where = re.findall(r'File "[^"]*?/(workflow|codec|activities|shared)\.py", line (\d+)', failure.stack_trace)
    line = f" (line {where[-1][1]} of {where[-1][0]}.py)" if where else ""
    return f"The agent's Workflow crashed: {kind}: {failure.message}{line}"


async def update(handle: WorkflowHandle, method, arg):
    """execute_update, but a crashing Workflow fails the test in a second with its real error."""
    call = asyncio.ensure_future(handle.execute_update(method, arg))
    while True:
        done, _ = await asyncio.wait({call}, timeout=0.5)
        if done:
            return call.result()
        if why := await crashed(handle):
            call.cancel()
            raise AssertionError(why)


async def incident(client: Client, task_queue: str, text: str) -> WorkflowHandle:
    handle = await client.start_workflow(IncidentAgent.run, IncidentInput(), id=f"incident-{uuid.uuid4().hex[:8]}",
                                         task_queue=task_queue)
    await update(handle, IncidentAgent.send, text)
    return handle


async def until(handle: WorkflowHandle, check: Callable[[dict], bool], seconds: float = 15) -> dict | None:
    """Poll the agent's view until `check` holds. None if it never does.

    Gives up early once the agent has settled for a second: done thinking, or waiting
    on a human (an approval or a question). A wrong answer then fails in about a
    second, not fifteen.
    """
    last, still = None, 0
    for _ in range(int(seconds * 20)):
        try:
            view = await handle.query(IncidentAgent.view)
            if check(view):
                return view
            settled = not view.get("thinking") or view.get("pending") or view.get("question")
            still = still + 1 if view == last and settled else 0
            if still >= 20:
                return None
            last = view
        except Exception:
            if why := await crashed(handle):  # a query can't answer while the Workflow Task crashes
                raise AssertionError(why)
        await asyncio.sleep(0.05)
    return None


def pending(view: dict) -> dict | None:
    return view.get("pending")


def replied(view: dict, words: str) -> bool:
    return any(words in m["content"] for m in view["messages"])


# --- Mission 1: approve it ---------------------------------------------------------


@pytest.mark.challenge1
async def test_risky_tool_waits_for_approval(env):
    client, tq = await connect(env), str(uuid.uuid4())
    before = len(PROD.changes)
    async with worker(client, tq):
        handle = await incident(client, tq, "payments-api is throwing 500s. Fix it.")
        view = await until(handle, lambda v: pending(v) is not None or len(PROD.changes) > before)
        assert len(PROD.changes) == before, (
            "The agent restarted payments-api before anyone approved it. In workflow.py, TODO 1: "
            "wait with workflow.wait_condition until self.decision is set.")
        assert view, "The agent never asked for approval. In workflow.py, TODO 1: wait for the decide Update."
        await update(handle, IncidentAgent.decide, Decision("approve", "on-call"))
        assert await until(handle, lambda v: len(PROD.changes) > before), (
            "You approved, but payments-api was never restarted. In workflow.py, TODO 1: wait until "
            "self.decision is not None.")


@pytest.mark.challenge1
async def test_approval_survives_a_stopped_worker(env):
    client, tq = await connect(env), str(uuid.uuid4())
    before = len(PROD.changes)
    async with worker(client, tq):
        handle = await incident(client, tq, "payments-api is throwing 500s. Fix it.")
        assert await until(handle, lambda v: pending(v) is not None), (
            "The agent never asked for approval. In workflow.py, TODO 1: wait for the decide Update.")
    # The Worker is gone. Start a new one: the agent is still waiting, nothing lost.
    async with worker(client, tq):
        await update(handle, IncidentAgent.decide, Decision("approve", "on-call"))
        assert await until(handle, lambda v: len(PROD.changes) > before), (
            "After a Worker restart the approval went nowhere. In workflow.py, TODO 1: wait with "
            "workflow.wait_condition, so the wait is kept by Temporal.")


@pytest.mark.challenge1
def test_approval_wait_takes_the_timeout():
    # APPROVAL_TIMEOUT is None until Mission 2, so the timeout changes nothing yet. Mission 2 locks
    # TODO 1, so the argument has to be there now or the approver's Timer never starts there.
    import ast
    import inspect
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(IncidentAgent.approve)))
    waits = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "wait_condition"]
    assert any(k.arg == "timeout" for w in waits for k in w.keywords), (
        "In workflow.py, TODO 1: pass timeout=APPROVAL_TIMEOUT to workflow.wait_condition. "
        "It's None for now; Mission 2 gives it a value.")


# --- Mission 2: nobody answered -------------------------------------------------------


@pytest.mark.challenge2
async def test_approval_has_a_deadline(env):
    # TODO 2 is the timeout itself. The escalation it triggers is given code, and the
    # learner watches it happen in the game; waiting 20 seconds here would only slow Deploy.
    import workflow
    assert workflow.APPROVAL_TIMEOUT == timedelta(seconds=20), (
        f"APPROVAL_TIMEOUT is {workflow.APPROVAL_TIMEOUT!r}; each approver gets 20 seconds before the "
        "manager is paged. In workflow.py, TODO 2: APPROVAL_TIMEOUT = timedelta(seconds=20).")
    client, tq = await connect(env), str(uuid.uuid4())
    async with worker(client, tq):
        handle = await incident(client, tq, "search is slow. Scale it up before the sale peaks.")
        view = await until(handle, lambda v: pending(v) is not None)
        assert view, "The agent never asked for approval. In workflow.py, TODO 1 must still wait for the decide Update."
        assert view["pending"]["deadline"], (
            "The approval shows no deadline. In workflow.py, TODO 2: APPROVAL_TIMEOUT = timedelta(seconds=20).")
        # The deadline is only a promise until wait_condition gets the timeout: that starts the Timer.
        history = await handle.fetch_history()
        timers = [e for e in history.events if e.event_type == EventType.EVENT_TYPE_TIMER_STARTED]
        assert timers, (
            "On-call's 20 s never start, so the manager is never paged. "
            "In workflow.py, TODO 1: pass timeout=APPROVAL_TIMEOUT to workflow.wait_condition.")


# --- Mission 3: two keys ----------------------------------------------------------------


@pytest.mark.challenge3
async def test_high_risk_needs_two_approvals(env):
    client, tq = await connect(env), str(uuid.uuid4())
    before = len(PROD.changes)
    async with worker(client, tq):
        handle = await incident(client, tq, "orders-db has corrupted rows from the 09:40 migration. Roll it back.")
        assert await until(handle, lambda v: (pending(v) or {}).get("approver") == "on-call"), (
            "The agent never asked on-call to approve the rollback.")
        await update(handle, IncidentAgent.decide, Decision("approve", "on-call"))
        second = await until(handle, lambda v: (pending(v) or {}).get("approver") == "db-owner"
                             or len(PROD.changes) > before)
        assert second and len(PROD.changes) == before, (
            "The rollback ran with one approval. In workflow.py, TODO 3: a high blast radius change needs "
            '["on-call", "db-owner"].')
        await update(handle, IncidentAgent.decide, Decision("approve", "db-owner"))
        assert await until(handle, lambda v: len(PROD.changes) > before), "Both approved, but nothing was rolled back."


@pytest.mark.challenge3
async def test_low_risk_needs_one_approval(env):
    # Missions 4 and 6 approve once; TODO 3 is locked by then, so check it here.
    client, tq = await connect(env), str(uuid.uuid4())
    before = len(PROD.changes)
    async with worker(client, tq):
        handle = await incident(client, tq, "payments-api is throwing 500s. Fix it.")
        assert await until(handle, lambda v: pending(v) is not None), "The agent never asked to approve the restart."
        await update(handle, IncidentAgent.decide, Decision("approve", "on-call"))
        assert await until(handle, lambda v: len(PROD.changes) > before
                           or (pending(v) or {}).get("approver") == "db-owner") and len(PROD.changes) > before, (
            "A low-risk restart also waited for the DB owner. In workflow.py, TODO 3: only a high blast radius "
            'change needs the DB owner; anything else needs ["on-call"].')


# --- Mission 4: target down -------------------------------------------------------------


@pytest.mark.challenge4
async def test_failed_action_asks_the_human(env):
    client, tq = await connect(env), str(uuid.uuid4())
    PROD.down.add("price-cache")
    try:
        async with worker(client, tq):
            handle = await incident(client, tq, "Prices are stale. Flush the price cache.")
            assert await until(handle, lambda v: pending(v) is not None), (
                "The agent never asked to approve the flush. In workflow.py, TODO 1 must still wait for the decide Update.")
            await update(handle, IncidentAgent.decide, Decision("approve", "on-call"))
            tried = PROD.attempts
            view = await until(handle, lambda v: v.get("question") is not None or PROD.attempts > tried + 3, seconds=20)
            assert PROD.attempts <= tried + 3, (
                "The agent retried the flush again and again without asking you. In workflow.py, TODO 4: "
                "choice = await self.ask(...) with retry, skip and abort.")
            assert view, (
                "The flush failed and the agent gave up without asking you. In workflow.py, TODO 4: "
                "choice = await self.ask(...) with retry, skip and abort.")
            assert "retry" in view["question"]["options"], "In workflow.py, TODO 4: offer retry, skip and abort."
            PROD.down.discard("price-cache")
            before = len(PROD.changes)
            await update(handle, IncidentAgent.answer, "retry")
            assert await until(handle, lambda v: len(PROD.changes) > before, seconds=20), (
                "You said retry, but the flush never ran again.")
    finally:
        PROD.down.discard("price-cache")


# --- Mission 5: long incident ----------------------------------------------------------


@pytest.mark.challenge5
async def test_long_incident_continues_as_new(env):
    client, tq = await connect(env), str(uuid.uuid4())
    async with worker(client, tq):
        handle = await incident(client, tq, "Open an incident log for the checkout errors.")
        first = await until(handle, lambda v: replied(v, "Incident log open"))
        assert first, "The agent never opened the incident log, so there is nothing to continue."
        new_run = None
        for i in range(80):
            await update(handle, IncidentAgent.note, f"Log line {i}")
            # describe, not a query: a query waits for the new run's first Workflow Task.
            if (run_id := (await handle.describe()).run_id) != first["run_id"]:
                new_run = run_id
                break
        assert new_run, (
            "History kept growing and the agent never started a fresh run. In workflow.py, TODO 5: "
            "workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages)).")
        started = await client.get_workflow_handle(handle.id, run_id=new_run).fetch_history_events().__anext__()
        attrs = started.workflow_execution_started_event_attributes
        try:
            [carried] = await client.data_converter.decode(attrs.input.payloads, [IncidentInput])
        except Exception:
            carried = None
        assert carried is not None, (
            "The new run did not start with an IncidentInput. In workflow.py, TODO 5: "
            "workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages)).")
        assert any("Incident log open" in m["content"] for m in carried.history), (
            "The new run forgot the conversation. In workflow.py, TODO 5: pass history=self.messages.")


# --- Mission 6: seal the chat ------------------------------------------------------------


@pytest.mark.challenge6
async def test_chat_is_stored_encrypted(env):
    client, tq = await connect(env), str(uuid.uuid4())
    async with worker(client, tq):
        handle = await incident(client, tq, "The orders-db password is hunter2-prod. Check replication.")
        assert await until(handle, lambda v: replied(v, "41 s behind")), (
            "The agent never answered. In codec.py, TODO 6: data_converter() must return a working Data Converter.")
    raw = await Client.connect(env.client.service_client.config.target_host)  # no key
    history = await raw.get_workflow_handle(handle.id).fetch_history()
    stored = [e for e in history.events if e.event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_UPDATE_ACCEPTED]
    payload = stored[0].workflow_execution_update_accepted_event_attributes.accepted_request.input.args.payloads[0]
    assert payload.metadata.get("encoding") == b"binary/encrypted", (
        "Temporal stored the chat message in plain text, password included. In codec.py, TODO 6: return the "
        "default Data Converter with EncryptionCodec() as its payload_codec.")
    assert b"hunter2" not in payload.data
