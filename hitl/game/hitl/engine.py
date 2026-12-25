"""The Lab's rules: its Missions, what each one's Deploy edits, and progress.

In Codespaces (HITL_NAV=game) the Lab is eleven Missions: five on a plain agent that
becomes durable, then the six Human in the Loop Missions. On Instruqt it is those six alone.

Pure state, no processes, so the rules are unit-tested without a sandbox
(tests/test_engine.py). server.py does the real work and reports what happened.
The steps inside a Mission live in the page (static/game.js); the server keeps
the facts those steps read: what was deployed, decided, stopped, seen.
"""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Mission:
    name: str
    file: str
    todo: str
    hint: str
    solution: str
    # Flags that must be set before the Mission counts as complete (the page checks the rest).
    proof: tuple[str, ...]
    # What the page and the server call this Mission, wherever it sits in the Lab.
    key: str = ""
    # workshop-check's argument: a Challenge number, or the pytest marker of this Mission's tests.
    check: str = ""
    # What runs as the ops agent: "plain" is agent.py as a bare process; "durable" and "hitl"
    # are a Temporal Worker running this Workflow.
    kind: str = "hitl"
    workflow: str = "IncidentAgent"


STEP = """reply = await ask_model(messages)
messages.append(reply)
if not reply.get("tool_calls"):
    return reply["content"]
for call in reply["tool_calls"]:
    result = await run_tool(call)
    messages.append(tool_message(call, result))
return None"""
RETRY = """for attempt in range(4):
    try:
        return await call_model(messages)
    except openai.APIError:
        await asyncio.sleep(0.2 * 2**attempt)
return await call_model(messages)"""
RESUME = """def checkpoint(messages):
    PROGRESS.write_text(json.dumps(messages))

def restore():
    return json.loads(PROGRESS.read_text()) if PROGRESS.exists() else []"""
ACTIVITY = """result = await workflow.execute_activity(
    apply_change, change,
    start_to_close_timeout=timedelta(seconds=10),
    retry_policy=RetryPolicy(initial_interval=timedelta(seconds=1)))"""

# The plain agent, broken and fixed by hand, then on Temporal.
DURABLE = [
    Mission("Build", "agent.py", "TODO 1",
            "Ask the model, add its reply, then either return its content or run each tool call and add its result.",
            STEP, ("fixed", "replied"), "build", "build", "plain"),
    Mission("Break", "agent.py", "", "Nothing to write here: stop the agent, then make the LLM provider flaky.",
            "", ("stopped", "forgot", "crashed"), "break", "", "plain"),
    Mission("Retry", "agent.py", "TODO 3",
            "Wrap call_model in a loop of 5 tries. Catch openai.APIError and sleep 0.2 * 2**attempt before the next try.",
            RETRY, ("fixed", "replied"), "retry", "retry", "plain"),
    Mission("Resume", "agent.py", "TODO 4",
            "checkpoint() writes json.dumps(messages) to PROGRESS. restore() reads it back, or returns [] if there is no file.",
            RESUME, ("stopped", "resumed", "fixed", "replied"), "resume", "resume", "plain"),
    Mission("Durable", "durable.py", "TODO 5",
            "Call workflow.execute_activity(apply_change, change, ...) with a start_to_close_timeout and a RetryPolicy.",
            ACTIVITY, ("stopped", "restarted", "fixed", "replied"), "durable", "durable", "durable", "DurableAgent"),
]

HITL = {
    1: Mission("Approve it", "workflow.py", "TODO 1",
               "Wait until the decide Update sets self.decision. Pass timeout=APPROVAL_TIMEOUT.",
               "await workflow.wait_condition(lambda: self.decision is not None, timeout=APPROVAL_TIMEOUT)",
               ("decided", "restarted"), "approve", "1"),
    2: Mission("Nobody answered", "workflow.py", "TODO 2",
               "Give each approver 20 seconds: a timedelta, not None.",
               "APPROVAL_TIMEOUT: timedelta | None = timedelta(seconds=20)",
               ("escalated", "decided"), "timeout", "2"),
    3: Mission("Two keys", "workflow.py", "TODO 3",
               'A high blast radius change needs ["on-call", "db-owner"]. Anything else needs ["on-call"].',
               'levels = ["on-call", "db-owner"] if change.blast_radius == "high" else ["on-call"]',
               ("decided",), "two-keys", "3"),
    4: Mission("Target down", "workflow.py", "TODO 4",
               "Ask the human with self.ask(text, options) and keep their answer in choice.",
               'choice = await self.ask(f"{change.summary} failed: {err.cause}", ["retry", "skip", "abort"])',
               ("answered",), "target-down", "4"),
    5: Mission("Long incident", "workflow.py", "TODO 5",
               "Continue as new with an IncidentInput that carries model=self.model and history=self.messages.",
               "workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages))",
               ("continued",), "long", "5"),
    6: Mission("Seal the chat", "codec.py", "TODO 6",
               "Return the default Data Converter with EncryptionCodec() as its payload_codec.",
               "return dataclasses.replace(temporalio.converter.default(), payload_codec=EncryptionCodec())",
               ("codec",), "seal", "6"),
}


def lab(full: bool) -> dict[int, Mission]:
    """The Lab's Missions, numbered straight through."""
    hitl = list(HITL.values())
    return dict(enumerate((DURABLE + hitl) if full else hitl, 1))


MISSIONS = lab(os.environ.get("HITL_NAV") == "game")
LAST = max(MISSIONS)

# After this many failed Deploys in a Mission, HQ offers to patch the code.
PATCH_AFTER = 2

# Flags the page may set: what it saw the learner do in the Temporal UI.
PAGE_FLAGS = {"ui_update", "ui_timer", "ui_update2", "ui_fail", "ui_newrun", "ui_leak", "ui_sealed", "ui_decoded"}


@dataclass
class State:
    mission: int = 1
    done: list[int] = field(default_factory=list)
    deployed: list[int] = field(default_factory=list)
    flags: dict[str, list[str]] = field(default_factory=dict)
    incidents: dict[str, str] = field(default_factory=dict)   # mission -> Workflow ID
    failures: dict[str, int] = field(default_factory=dict)
    patched: list[int] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)



class Engine:
    def __init__(self, path: Path, missions: dict[int, Mission] | None = None) -> None:
        self.path = path
        self.missions = missions or MISSIONS
        self.last = max(self.missions)
        self.state = State()
        if path.exists():
            self.state = State(**json.loads(path.read_text()))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(self.state), indent=2))

    @property
    def mission(self) -> Mission:
        return self.missions[self.state.mission]

    # --- facts ------------------------------------------------------------------

    def flags(self, mission: int | None = None) -> list[str]:
        return self.state.flags.get(str(mission or self.state.mission), [])

    def flag(self, name: str) -> bool:
        """Record a fact about the current Mission. True if it is new."""
        have = self.state.flags.setdefault(str(self.state.mission), [])
        if name in have:
            return False
        have.append(name)
        self.save()
        return True

    def unflag(self, *names: str) -> None:
        """Forget facts about the current Mission: the learner is doing that part again."""
        key = str(self.state.mission)
        self.state.flags[key] = [f for f in self.state.flags.get(key, []) if f not in names]
        self.save()

    def deployed(self, mission: int | None = None) -> bool:
        """This Mission's TODO is deployed. A Mission with nothing to write has nothing to deploy."""
        m = mission or self.state.mission
        return m in self.state.deployed or not self.missions[m].todo

    def number(self, key: str) -> int | None:
        return next((n for n, m in self.missions.items() if m.key == key), None)

    def sealed(self) -> bool:
        """Seal the chat's code is deployed: the chat is encrypted from now on."""
        return self.number("seal") in self.state.deployed

    @property
    def finished(self) -> bool:
        return self.last in self.state.done

    def record_deploy(self) -> None:
        if self.state.mission not in self.state.deployed:
            self.state.deployed.append(self.state.mission)
        self.save()

    def record_deploy_failure(self) -> int:
        key = str(self.state.mission)
        self.state.failures[key] = self.state.failures.get(key, 0) + 1
        self.save()
        return self.state.failures[key]

    def record_patch(self) -> None:
        if self.state.mission not in self.state.patched:
            self.state.patched.append(self.state.mission)
        self.save()

    def can_patch(self) -> bool:
        return not self.deployed() and self.state.failures.get(str(self.state.mission), 0) >= PATCH_AFTER

    # --- incidents ----------------------------------------------------------------

    def incident(self) -> str | None:
        return self.state.incidents.get(str(self.state.mission))

    def new_incident(self) -> str:
        wid = f"incident-{4100 + self.state.mission}"
        taken = set(self.state.incidents.values())
        n = 2
        while wid in taken:
            wid = f"incident-{4100 + self.state.mission}-{n}"
            n += 1
        self.state.incidents[str(self.state.mission)] = wid
        self.save()
        return wid

    # --- progress -------------------------------------------------------------------

    def complete(self) -> None:
        """The page saw every step done. The server checks the facts it can prove."""
        m = self.state.mission
        if not self.deployed():
            raise ValueError(f"Deploy {self.mission.todo} first.")
        missing = [f for f in self.mission.proof if f not in self.flags()]
        if missing:
            raise ValueError("Not yet: " + ", ".join(missing) + ".")
        if m not in self.state.done:
            self.state.done.append(m)
        self.save()

    def skip(self) -> None:
        """The learner is stuck and moves on. Its TODO is already patched, so later Missions still work."""
        m = self.state.mission
        for done in (self.state.deployed, self.state.done, self.state.skipped):
            if m not in done:
                done.append(m)
        self.save()

    def advance(self) -> int:
        if self.state.mission not in self.state.done:
            raise ValueError(f"Mission {self.state.mission} isn't complete yet.")
        if self.state.mission >= self.last:
            raise ValueError("Every Mission is complete.")
        self.state.mission += 1
        self.save()
        return self.state.mission

    def goto(self, mission: int) -> None:
        """Instruqt opened this Mission's page. Its pages are gated, so every earlier Mission
        was checked (or solved for the learner) already."""
        if mission not in self.missions:
            raise ValueError(f"There is no Mission {mission}.")
        for m in range(1, mission):
            for done in (self.state.deployed, self.state.done):
                if m not in done:
                    done.append(m)
        self.state.mission = mission
        self.save()

    def view(self) -> dict:
        s, m = self.state, self.mission
        return {
            "mission": s.mission, "name": m.name, "file": m.file, "todo": m.todo,
            "key": m.key, "kind": m.kind, "last": self.last,
            "done": s.done, "deployed": self.deployed(), "flags": self.flags(),
            "can_patch": self.can_patch(), "failures": s.failures.get(str(s.mission), 0),
            "complete": self.finished, "sealed": self.sealed(), "skipped": s.skipped,
        }
