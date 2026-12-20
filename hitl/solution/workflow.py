"""The ops agent: one Workflow per incident.

The learner chats with it through the `send` Update. An LLM (OpenAI Agents SDK,
run by Temporal's plugin so every model call is an Activity) decides which tool
to use. Every tool that changes production asks a human first, and waits for
the `decide` Update. The waiting lives in Temporal, not in a process.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    # Pre-import pydantic internals so the sandbox snapshots them before the
    # first workflow task, as the Agents SDK builds its pydantic models.
    import annotated_types  # noqa: F401
    import pydantic_core  # noqa: F401
    import pydantic_core.core_schema  # noqa: F401
    from agents import Agent, Runner, function_tool

    from activities import apply_change, check_status, page_manager
    from shared import Change, Decision, IncidentInput

INSTRUCTIONS = """You are the ops agent for a small online shop. Production has these services:
payments-api, search, orders-db (with replica-2) and price-cache.
Use one tool to fix what the user reports, right away. Never ask the user a question first: pick
sensible values yourself (for example 12 replicas, or the snapshot from just before the problem).
Tools that change production wait for a human to approve, so acting is always safe.
If nothing needs fixing (a note, a log, a question about the incident), just reply.
After a tool returns, reply in one or two short sentences. Never invent results."""


@dataclass
class Pending:
    """The approval the agent is waiting for, as the game and the Temporal UI show it."""

    summary: str
    approver: str
    levels: list[str]
    deadline: str | None = None


@dataclass
class Question:
    text: str
    options: list[str] = field(default_factory=list)


# TODO 2 start
# How long each approver has before the agent escalates: 20 seconds. None waits forever.
APPROVAL_TIMEOUT: timedelta | None = timedelta(seconds=20)
# TODO 2 end


@workflow.defn
class IncidentAgent:
    @workflow.init
    def __init__(self, inp: IncidentInput) -> None:
        self.model = inp.model
        self.messages: list[dict] = list(inp.history)
        self.inbox: list[dict] = []
        self.pending: Pending | None = None
        self.decision: Decision | None = None
        self.question: Question | None = None
        self.answer_given: str | None = None
        self.thinking = False

    # --- the conversation -----------------------------------------------------

    @workflow.run
    async def run(self, inp: IncidentInput) -> str:
        while True:
            await workflow.wait_condition(lambda: bool(self.inbox))
            await self.handle(self.inbox.pop(0))
            # Only with nothing queued: a message still in the inbox would not reach the new run.
            if workflow.info().is_continue_as_new_suggested() and not self.inbox:
                # Let any Update still running (a chat message, an approval) finish first.
                await workflow.wait_condition(workflow.all_handlers_finished)
                # TODO 5 start
                # Start a fresh run of this Workflow that keeps the conversation.
                workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages))
                # TODO 5 end

    @workflow.update
    def send(self, text: str) -> None:
        """A chat message from the human."""
        self.inbox.append({"kind": "chat", "text": text})

    @workflow.update
    def note(self, text: str) -> None:
        """A line for the incident log. No LLM call."""
        self.inbox.append({"kind": "note", "text": text})

    @workflow.query
    def view(self) -> dict:
        return {
            "messages": self.messages,
            "pending": self.pending,
            "question": self.question,
            "thinking": self.thinking,
            "run_id": workflow.info().run_id,
        }

    def say(self, text: str, role: str = "assistant", kind: str = "status") -> None:
        self.messages.append({"role": role, "content": text, "kind": kind})

    async def handle(self, item: dict) -> None:
        if item["kind"] == "note":
            self.say(item["text"], kind="note")
            return
        self.messages.append({"role": "user", "content": item["text"]})
        self.thinking = True
        try:
            result = await Runner.run(self.agent(), input=self.conversation())
            self.say(str(result.final_output), kind="reply")
        finally:
            self.thinking = False

    def conversation(self) -> list:
        """What the LLM sees: the chat itself, without status lines."""
        return [{"role": m["role"], "content": m["content"]}
                for m in self.messages if m.get("kind") in (None, "reply", "note")]

    def agent(self) -> Agent:
        @function_tool
        async def check(service: str) -> str:
            """Read how a service is doing. Changes nothing."""
            return await workflow.execute_activity(
                check_status, service, start_to_close_timeout=timedelta(seconds=10))

        @function_tool
        async def restart_service(service: str) -> str:
            """Restart a crashing service."""
            return await self.change(Change("restart", service, f"Restart {service}"))

        @function_tool
        async def scale_service(service: str, replicas: int) -> str:
            """Scale a slow service to more replicas."""
            return await self.change(Change("scale", service, f"Scale {service} to {replicas} replicas",
                                            args={"replicas": replicas}))

        @function_tool
        async def rollback_database(database: str, snapshot: str) -> str:
            """Roll a database back to a snapshot. Loses writes since then."""
            return await self.change(Change("rollback", database, f"Roll back {database} to {snapshot}",
                                            blast_radius="high", args={"snapshot": snapshot}))

        @function_tool
        async def flush_cache(cache: str) -> str:
            """Flush a cache that serves stale data."""
            return await self.change(Change("flush", cache, f"Flush {cache}"))

        @function_tool
        async def resync_replica(replica: str) -> str:
            """Resync a database replica that has fallen behind."""
            return await self.change(Change("resync", replica, f"Resync {replica}"))

        return Agent(
            name="Ops agent",
            instructions=INSTRUCTIONS,
            model=self.model,
            tools=[check, restart_service, scale_service, rollback_database, flush_cache, resync_replica],
        )

    # --- approvals ----------------------------------------------------------------

    async def change(self, change: Change) -> str:
        """Every change to production: approved first, then made."""
        self.say(f"I want to: {change.summary}. Waiting for approval.")
        decision = await self.approve_all(change)
        self.pending = None
        if decision.verdict != "approve":
            self.say(f"Not doing it: {decision.verdict} by {decision.approver}.")
            return f"{change.summary} was not done: {decision.verdict} by {decision.approver}."
        return await self.run_change(change)

    async def approve_all(self, change: Change) -> Decision:
        # TODO 3 start
        # A high blast radius change needs "on-call", then "db-owner". Anything else needs "on-call".
        levels = ["on-call", "db-owner"] if change.blast_radius == "high" else ["on-call"]
        # TODO 3 end
        decision = Decision("reject", "nobody")
        for level in levels:
            decision = await self.approve_with_escalation(change, level, levels)
            if decision.verdict != "approve":
                return decision
        return decision

    async def approve_with_escalation(self, change: Change, approver: str, levels: list[str]) -> Decision:
        try:
            return await self.approve(change, approver, levels)
        except asyncio.TimeoutError:  # wait_condition's timeout in approve() ran out
            self.say(f"No answer from {approver}. Paging the manager.")
            await workflow.execute_activity(page_manager, change, start_to_close_timeout=timedelta(seconds=10))
        try:
            return await self.approve(change, "manager", levels)
        except asyncio.TimeoutError:
            self.say("No answer from the manager either. I won't make the change.")
            return Decision("auto-rejected", "nobody answered")

    async def approve(self, change: Change, approver: str, levels: list[str]) -> Decision:
        """Show the approval card to one approver and wait for their decide Update."""
        deadline = workflow.now() + APPROVAL_TIMEOUT if APPROVAL_TIMEOUT else None
        self.pending = Pending(change.summary, approver, levels, deadline.isoformat() if deadline else None)
        self.decision = None
        # TODO 1 start
        # Wait here until the decide Update brings a decision, or APPROVAL_TIMEOUT runs out.
        await workflow.wait_condition(lambda: self.decision is not None, timeout=APPROVAL_TIMEOUT)
        # TODO 1 end
        assert self.decision is not None
        return self.decision

    @workflow.update
    def decide(self, decision: Decision) -> str:
        """A human approves or rejects the change the agent is waiting on."""
        self.decision = decision
        return f"{decision.verdict} by {decision.approver}"

    # --- making the change ------------------------------------------------------

    async def run_change(self, change: Change) -> str:
        while True:
            try:
                result = await workflow.execute_activity(
                    apply_change, change,
                    start_to_close_timeout=timedelta(seconds=10),
                    retry_policy=RetryPolicy(maximum_attempts=3, initial_interval=timedelta(seconds=1),
                                             backoff_coefficient=1.0),
                )
                return result
            except ActivityError as err:
                # TODO 4 start
                # Ask the human what to do instead of failing the incident.
                choice = await self.ask(f"{change.summary} failed: {err.cause}", ["retry", "skip", "abort"])
                # TODO 4 end
                if choice != "retry":
                    return f"{change.summary}: {choice}."

    async def ask(self, text: str, options: list[str]) -> str:
        """Put a question with choices in the chat and wait for the human's answer Update."""
        self.say(text + " What should I do?", kind="question")
        self.question, self.answer_given = Question(text, options), None
        await workflow.wait_condition(lambda: self.answer_given is not None)
        self.question = None
        assert self.answer_given is not None
        return self.answer_given

    @workflow.update
    def answer(self, choice: str) -> str:
        """The human's answer to the agent's question."""
        self.answer_given = choice
        return choice
