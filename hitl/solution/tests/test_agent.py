"""Missions 1, 3 and 4: the plain agent in agent.py. One test group per Mission, by marker.

These are the game's Deploy gate. A failing assertion's message is what the learner sees,
so each one names the file and the TODO. The model and production are faked here, so the
tests need no game server and take milliseconds.
"""

import asyncio
import json

import httpx
import openai
import pytest

import agent

BAD_DEPLOY = "A bad deploy broke payments-api, search and price-cache. Fix all three."
PLAN = [("restart_service", {"service": "payments-api"}),
        ("scale_service", {"service": "search", "replicas": 12}),
        ("flush_cache", {"cache": "price-cache"})]


def wants(n: int) -> dict:
    name, args = PLAN[n]
    return {"role": "assistant", "tool_calls": [
        {"id": f"call-{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class Lab:
    """A model that works through PLAN one tool at a time, and a production that records what ran."""

    def __init__(self, monkeypatch) -> None:
        self.asked, self.ran, self.fail_on = 0, [], None
        monkeypatch.setattr(agent, "call_model", self.call_model)
        monkeypatch.setattr(agent, "run_tool", self.run_tool)

    async def call_model(self, messages: list[dict]) -> dict:
        self.asked += 1
        if self.asked > 20:
            raise AssertionError("The agent keeps asking the model and never finishes. In agent.py, TODO 1: "
                                 "add the model's reply and every tool_message to messages.")
        if self.fail_on == self.asked:
            raise RuntimeError("the process died here")
        done = sum(1 for m in messages if m.get("role") == "tool")
        return wants(done) if done < len(PLAN) else {"role": "assistant", "content": "All three are fixed."}

    async def run_tool(self, call: dict) -> str:
        self.ran.append(call["function"]["name"])
        return f"{call['function']['name']}: done"


def provider_error(status: int) -> openai.APIError:
    request = httpx.Request("POST", "http://provider/v1/chat/completions")
    kind = openai.RateLimitError if status == 429 else openai.InternalServerError
    return kind(f"Error code: {status}", response=httpx.Response(status, request=request), body=None)


@pytest.fixture(autouse=True)
def progress(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "PROGRESS", tmp_path / "progress.json")
    return tmp_path / "progress.json"


# --- Mission 1: build -----------------------------------------------------------------


@pytest.mark.build
async def test_the_agent_runs_every_tool_the_model_asks_for(monkeypatch):
    lab = Lab(monkeypatch)
    messages = [{"role": "user", "content": BAD_DEPLOY}]
    answer = await asyncio.wait_for(agent.run_agent(messages), 5)
    assert lab.asked > 0, (
        "The agent answered without asking the model. In agent.py, TODO 1: start with "
        "reply = await ask_model(messages).")
    assert lab.ran, (
        "The model asked for a tool and the agent ran none. In agent.py, TODO 1: for each call in "
        'reply["tool_calls"], await run_tool(call).')
    assert lab.ran == [name for name, _ in PLAN], (
        f"The agent ran {len(lab.ran)} of the 3 tools the model wanted. In agent.py, TODO 1: after the "
        "tools, return None so the loop asks the model again.")
    assert answer == "All three are fixed.", (
        'The agent did not return the model\'s final answer. In agent.py, TODO 1: when the reply has no '
        '"tool_calls", return reply["content"].')


@pytest.mark.build
async def test_the_model_sees_its_own_replies_and_every_tool_result(monkeypatch):
    Lab(monkeypatch)
    messages = [{"role": "user", "content": BAD_DEPLOY}]
    await asyncio.wait_for(agent.run_agent(messages), 5)
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant", "tool", "assistant", "tool", "assistant", "tool", "assistant"], (
        "The conversation is missing messages. In agent.py, TODO 1: add the model's reply to messages, "
        "and add tool_message(call, result) for every tool you run.")


# --- Mission 3: retry ---------------------------------------------------------------------


@pytest.fixture
def naps(monkeypatch):
    """asyncio.sleep, recorded and instant."""
    slept: list[float] = []

    async def nap(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(agent.asyncio, "sleep", nap)
    return slept


@pytest.mark.retry
async def test_a_failing_provider_is_asked_again(monkeypatch, naps):
    calls = []

    async def flaky(messages: list[dict]) -> dict:
        calls.append(1)
        if len(calls) <= 2:
            raise provider_error(429 if len(calls) == 1 else 503)
        return {"role": "assistant", "content": "ok"}

    monkeypatch.setattr(agent, "call_model", flaky)
    try:
        reply = await agent.ask_model([])
    except openai.APIError:
        pytest.fail("The provider failed once and the agent gave up. In agent.py, TODO 3: catch "
                    "openai.APIError and call call_model again.")
    assert reply == {"role": "assistant", "content": "ok"}, (
        "ask_model did not return the model's reply. In agent.py, TODO 3: return what call_model returns.")
    assert naps and naps[:2] == pytest.approx([0.2, 0.4]), (
        f"The agent retried without backing off (it slept {naps}). In agent.py, TODO 3: "
        "await asyncio.sleep(0.2 * 2**attempt) between tries.")


@pytest.mark.retry
async def test_the_agent_gives_up_after_five_tries(monkeypatch, naps):
    calls = []

    async def down(messages: list[dict]) -> dict:
        calls.append(1)
        if len(calls) > 50:
            raise AssertionError("stop")
        raise provider_error(503)

    monkeypatch.setattr(agent, "call_model", down)
    with pytest.raises((openai.APIError, AssertionError)):
        await agent.ask_model([])
    assert len(calls) == 5, (
        f"The provider stayed down and the agent tried {len(calls)} times. In agent.py, TODO 3: "
        "try 5 times, then let the error out.")


# --- Mission 4: resume --------------------------------------------------------------------


@pytest.mark.resume
def test_progress_is_written_and_read_back(progress):
    assert agent.restore() == [], (
        "restore() must return [] when there is no progress file yet. In agent.py, TODO 4.")
    messages = [{"role": "user", "content": BAD_DEPLOY}, wants(0)]
    agent.checkpoint(messages)
    assert progress.exists(), (
        "checkpoint() wrote no file. In agent.py, TODO 4: PROGRESS.write_text(json.dumps(messages)).")
    assert agent.restore() == messages, (
        "restore() did not return what checkpoint() saved. In agent.py, TODO 4: "
        "json.loads(PROGRESS.read_text()) when PROGRESS exists.")


@pytest.mark.resume
async def test_a_restarted_agent_does_not_redo_finished_steps(monkeypatch):
    lab = Lab(monkeypatch)
    lab.fail_on = 3  # the process dies as it asks the model for the third time
    messages = [{"role": "user", "content": BAD_DEPLOY}]
    agent.checkpoint(messages)
    with pytest.raises(RuntimeError):
        await asyncio.wait_for(agent.run_agent(messages), 5)
    # A new process: all it has is the file.
    lab.fail_on = None
    restored = agent.restore()
    assert restored, "After a crash restore() came back empty. In agent.py, TODO 4: save in checkpoint()."
    answer = await asyncio.wait_for(agent.run_agent(restored), 5)
    assert answer == "All three are fixed."
    assert lab.ran == [name for name, _ in PLAN], (
        f"After a restart the agent ran {lab.ran}: it redid steps it had finished. In agent.py, TODO 4: "
        "checkpoint() must save all of messages, and restore() must return them.")
