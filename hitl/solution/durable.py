"""The same agent on Temporal: the loop from agent.py, as a Workflow.

Compare it with agent.py. The loop and the step are the same. What is gone: the retry loop
and the progress file. Each model call and each change to production is an Activity, so
Temporal retries it when it fails and records its result when it finishes. A Worker that
dies loses nothing: the next one carries on from the last recorded step.
"""

import json
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from activities import apply_change, ask_model, check_status
    from production import to_change, tool_message
    from shared import IncidentInput


@workflow.defn
class DurableAgent:
    @workflow.init
    def __init__(self, inp: IncidentInput) -> None:
        self.messages: list[dict] = []   # what the model reads
        self.chat: list[dict] = []       # what Mission Control shows
        self.inbox: list[str] = []
        self.thinking = False

    @workflow.run
    async def run(self, inp: IncidentInput) -> None:
        while True:
            await workflow.wait_condition(lambda: bool(self.inbox))
            self.messages.append({"role": "user", "content": self.inbox.pop(0)})
            self.thinking = True
            answer = await self.run_agent()
            self.thinking = False
            self.say(answer, kind="reply")

    @workflow.update
    def send(self, text: str) -> None:
        """A chat message from the human."""
        self.inbox.append(text)
        self.chat.append({"role": "user", "content": text})

    @workflow.query
    def view(self) -> dict:
        return {"messages": self.chat, "pending": None, "question": None,
                "thinking": self.thinking, "run_id": workflow.info().run_id}

    def say(self, text: str, kind: str = "status") -> None:
        self.chat.append({"role": "assistant", "content": text, "kind": kind})

    # --- the agent: the same loop and step as agent.py --------------------------------

    async def run_agent(self) -> str:
        while True:
            answer = await self.step()
            if answer is not None:
                return answer

    async def step(self) -> str | None:
        # The model call is an Activity: a 429, a 503 or a timeout is retried by Temporal.
        reply = await workflow.execute_activity(
            ask_model, self.messages,
            start_to_close_timeout=timedelta(seconds=5),
            retry_policy=RetryPolicy(initial_interval=timedelta(milliseconds=200)))
        self.messages.append(reply)
        if not reply.get("tool_calls"):
            return reply["content"]
        for call in reply["tool_calls"]:
            result = await self.run_tool(call)
            self.messages.append(tool_message(call, result))
        return None

    async def run_tool(self, call: dict) -> str:
        # The key names this change. If the Activity runs twice (its Worker died before it
        # could report back), production sees the same key and does not repeat the change.
        change = to_change(call, key=f"{workflow.info().workflow_id}/{call['id']}")
        if change is None:
            service = json.loads(call["function"]["arguments"] or "{}").get("service", "")
            return await workflow.execute_activity(check_status, service, start_to_close_timeout=timedelta(seconds=5))
        self.say(f"{change.summary}…")
        # TODO 5 start
        # Make the change as an Activity, the way step() calls ask_model: execute apply_change
        # with change, a start_to_close_timeout of 10 seconds, and a RetryPolicy whose
        # initial_interval is 1 second.
        result = await workflow.execute_activity(
            apply_change, change,
            start_to_close_timeout=timedelta(seconds=10),
            retry_policy=RetryPolicy(initial_interval=timedelta(seconds=1)))
        # TODO 5 end
        self.say(result)
        return result
