"""The Lab's game server: one page, real Temporal, the learner's real code.

    uv run python -m hitl.server        (from game/, serves on 0.0.0.0:8080)

Everything is real in the Sandbox:
  Chat     starts an IncidentAgent Workflow and sends the `send` Update
  Approve  sends the `decide` Update; Retry/Skip/Abort sends `answer`
  Deploy   tests what the learner saved in VS Code (exercise/, the gated Check of
           ADR 0002), copies it to the deployed folder and restarts the agent's Worker
           from there, so code that failed its tests never runs
  Stop     stops the Worker process; Start starts it again

Production is a pretend system served here under /api/production. The agent's
Activities change it, and the Control Panel can take the cache offline.

The real Temporal Web UI (ui-server) is served from this origin under /ui, so
the page can frame it and point coach marks inside it. /codec is a Codec Server
the learner connects that UI to in Mission 6.

In Codespaces the Lab opens with five Missions on a plain agent (engine.py). There the
ops agent is agent.py as a bare process: it takes chat messages from /api/agent, asks a
pretend LLM provider served here under /api/llm (which the learner can make fail), and
changes the same Production. Stop kills that process, and its memory goes with it.

On Instruqt 2.0 each Mission is its own page: the page's setup script loads the
Mission (POST /api/mission), its Check reads /api/state, and its Solve for me
calls POST /api/solve. Caddy serves this app and VS Code (code-server, /code) on
one port, so the page can frame both.
"""

import asyncio
import contextlib
import dataclasses
import importlib.util
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import temporalio.converter
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from google.protobuf import json_format
from pydantic import BaseModel
from temporalio.api.common.v1 import Payloads
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.converter import PayloadCodec

from hitl.engine import MISSIONS, PAGE_FLAGS, Engine

WORKSHOP = Path(os.environ.get("HITL_WORKSHOP", "/root/workshop/human-in-the-loop"))
EXERCISE, SOLUTION = WORKSHOP / "exercise", WORKSHOP / "solution"
# What the agent's Worker runs: the Exercise as of the last Deploy that passed its tests.
# The learner edits exercise/ freely in VS Code; a broken save never reaches the agent.
DEPLOYED = Path(os.environ.get("HITL_DEPLOYED", "/root/.hitl/deployed"))
# The Exercise as shipped, to tell whether the learner has changed a TODO yet.
PRISTINE = Path(os.environ.get("HITL_PRISTINE", "/root/.hitl/pristine"))
SOURCE = ("*.py", "pyproject.toml", "uv.lock")
STATE = Path(os.environ.get("HITL_STATE", "/root/.hitl/state.json"))
STATIC = Path(__file__).parent / "static"
PORT = int(os.environ.get("HITL_PORT", "8080"))
TEMPORAL = os.environ.get("HITL_TEMPORAL", "127.0.0.1:7233")
UI_PORT, UI_ROOT = int(os.environ.get("HITL_UI_PORT", "8235")), Path(os.environ.get("HITL_UI_ROOT", "/opt/hitl-ui"))
TASK_QUEUE = "ops-agent"
HOP_HEADERS = {"content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive"}
# The plain agent's progress file (Resume). In the Exercise folder, so the learner can open it.
PROGRESS = EXERCISE / "progress.json"
ENV = {**os.environ, "UV_FROZEN": "1", "TEMPORAL_API_KEY": "", "PYTHONUNBUFFERED": "1",
       "PRODUCTION_URL": f"http://127.0.0.1:{PORT}/api/production", "TEMPORAL_ADDRESS": TEMPORAL,
       "LLM_URL": f"http://127.0.0.1:{PORT}/api/llm/v1", "AGENT_GAME_URL": f"http://127.0.0.1:{PORT}/api/agent",
       "AGENT_PROGRESS": str(PROGRESS)}
MODEL = os.environ.get("AGENT_MODEL", "scripted")
# Who moves the learner between Missions: "game" shows the page's own Mission bar (Hint,
# Solve for me, Next mission). Unset, Instruqt's pages and its Check do it.
NAV = os.environ.get("HITL_NAV", "")
# Deploy's tests run in a warm tester (tester.py) against their own dev server, so a
# Mission's tests take about a second. Same continue-as-new threshold as the tests'.
TEST_TEMPORAL_PORT = os.environ.get("HITL_TEST_TEMPORAL_PORT", "7299")
TESTER_SOCKET = os.environ.get("HITL_TESTER_SOCKET", "/tmp/hitl-tester.sock")


def todo_bounds(lines: list[str], todo: str) -> tuple[int, int]:
    start = next(i for i, l in enumerate(lines) if re.search(rf"#\s*{todo} start\b", l))
    end = next(i for i, l in enumerate(lines) if re.search(rf"#\s*{todo} end\b", l))
    return start, end


def todo_block(path: Path, todo: str) -> str | None:
    """The lines between `# TODO N start` and `# TODO N end`, or None if the markers are gone."""
    try:
        lines = path.read_text().splitlines()
        s, e = todo_bounds(lines, todo)
    except (OSError, StopIteration):
        return None
    return "\n".join(lines[s + 1:e])


def copy_source(src: Path, dst: Path) -> None:
    """The Exercise's own files (not its venv or tests), with the venv linked in."""
    dst.mkdir(parents=True, exist_ok=True)
    for pattern in SOURCE:
        for f in src.glob(pattern):
            shutil.copy2(f, dst / f.name)
    venv = dst / ".venv"
    if (src / ".venv").exists() and not venv.exists():
        venv.symlink_to(src / ".venv")


def syntax_error(name: str, content: str) -> dict | None:
    """Where Python can't read the file, if anywhere."""
    try:
        compile(content, name, "exec", dont_inherit=True)
    except SyntaxError as e:
        return {"line": e.lineno or 1, "col": e.offset or 1, "message": f"{type(e).__name__}: {e.msg}"}
    return None


def load_codec():
    """The Solution's EncryptionCodec: your team's copy of the key."""
    spec = importlib.util.spec_from_file_location("team_codec", SOLUTION / "codec.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.EncryptionCodec()


class GameCodec(PayloadCodec):
    """The game reads sealed Payloads always, and seals what it sends once Mission 6 is deployed."""

    def __init__(self, engine: Engine) -> None:
        self.engine, self.key = engine, load_codec()

    async def encode(self, payloads):
        return await self.key.encode(payloads) if self.engine.sealed() else list(payloads)

    async def decode(self, payloads):
        return await self.key.decode(payloads)


# --- production: the pretend system the agent changes --------------------------------

def healthy() -> dict:
    return {"payments-api": ["ok", "200 · 41 ms"], "search": ["ok", "p99 180 ms"],
            "orders-db": ["ok", "lag 0.2 s"], "price-cache": ["ok", "hit 97%"]}


# A bad deploy: three services broken at once, so fixing them takes the agent several steps.
BAD_DEPLOY = {"payments-api": ["down", "HTTP 500 · 38%"], "search": ["warn", "p99 2.4 s"],
              "price-cache": ["warn", "stale · 6 h old"]}
BROKEN = {
    "build": BAD_DEPLOY, "break": BAD_DEPLOY, "retry": BAD_DEPLOY, "resume": BAD_DEPLOY, "durable": BAD_DEPLOY,
    "approve": {"payments-api": ["down", "HTTP 500 · 38%"]},
    "timeout": {"search": ["warn", "p99 2.4 s"]},
    "two-keys": {"orders-db": ["down", "bad rows 1,204"]},
    "target-down": {"price-cache": ["warn", "stale · 6 h old"]},
    "long": {"payments-api": ["warn", "checkout errors 4%"]},
    "seal": {"orders-db": ["warn", "replica-2 lag 41 s"]},
}
# How long a change takes. Longer where the Mission asks the learner to stop the agent mid-change.
CHANGE_SECONDS = {"break": 3.0, "resume": 3.0, "durable": 3.0}
# Missions that open with the LLM provider failing.
FLAKY = {"retry", "durable"}
DOING = {"restart": "Restart", "scale": "Scale", "rollback": "Roll back", "flush": "Flush", "resync": "Resync"}
DID = {"restart": "restarted", "scale": "scaled", "rollback": "rolled back", "flush": "flushed", "resync": "resynced"}
FIXED = {
    "restart": ("payments-api", "200 · 44 ms", "payments-api restarted. Errors are back under 0.1%."),
    "scale": ("search", "p99 190 ms · 12 replicas", "search runs 12 replicas. p99 is 190 ms."),
    "rollback": ("orders-db", "lag 0.3 s · bad rows 0", "orders-db is back on the 06:00 snapshot. Bad rows: 0."),
    "flush": ("price-cache", "hit 92% · fresh", "price-cache flushed. Prices are current."),
    "resync": ("orders-db", "lag 0.2 s", "replica-2 is back in sync."),
}


class Production:
    def __init__(self) -> None:
        self.services = healthy()
        self.cache_up = True
        self.pages: list[str] = []
        self.broken: set[str] = set()       # what this Mission broke
        self.fixed: set[str] = set()        # what a change has fixed since
        self.applied: dict[str, int] = {}   # how many times each change was made
        self.keys: dict[str, asyncio.Task] = {}  # changes that came with a key, by key

    def reset(self, key: str) -> None:
        broken = BROKEN.get(key, {})
        self.services = {**healthy(), **{name: list(state) for name, state in broken.items()}}
        self.cache_up = True
        self.broken, self.fixed, self.applied, self.keys = set(broken), set(), {}, {}

    @property
    def all_fixed(self) -> bool:
        return bool(self.broken) and self.broken <= self.fixed

    def status(self, service: str) -> str:
        if service in ("orders-db", "replica-2"):
            return f"orders-db is {self.services['orders-db'][1]}."
        state = self.services.get(service)
        return f"{service}: {state[1]}" if state else f"There is no service called {service}."


# --- the pretend LLM provider ---------------------------------------------------------------
# What the model does for each kind of report: the tools to use, in order.
PLANS = [
    (r"bad deploy|all three", [("restart_service", {"service": "payments-api"}),
                               ("scale_service", {"service": "search", "replicas": 12}),
                               ("flush_cache", {"cache": "price-cache"})]),
    (r"\b500|crash|restart", [("restart_service", {"service": "payments-api"})]),
    (r"slow|scale", [("scale_service", {"service": "search", "replicas": 12})]),
    (r"corrupt|roll ?back|migration", [("rollback_database", {"database": "orders-db", "snapshot": "06:00"})]),
    (r"stale|flush", [("flush_cache", {"cache": "price-cache"})]),
    (r"resync|rotated", [("resync_replica", {"replica": "replica-2"})]),
]
# A flaky provider's answers, in a fixed order, so every learner sees the same failures and
# five tries always get through.
FAILURES = ["429", "503", "ok", "timeout", "ok"]


class Provider:
    """An OpenAI-compatible chat completions endpoint that plays a model which knows the runbook."""

    def __init__(self) -> None:
        self.flaky = False
        self.calls = 0
        self.errors = 0

    def set(self, flaky: bool) -> None:
        self.flaky, self.calls, self.errors = flaky, 0, 0

    def outcome(self) -> str:
        if not self.flaky:
            return "ok"
        kind = FAILURES[self.calls % len(FAILURES)]
        self.calls += 1
        if kind != "ok":
            self.errors += 1
        return kind

    @staticmethod
    def answer(messages: list[dict]) -> dict:
        """The model's next message: the next tool of its plan, or its closing words."""
        u = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
        if u < 0:
            return {"role": "assistant", "content": "Tell me what's wrong."}
        said, after = str(messages[u].get("content") or "").lower(), messages[u + 1:]
        ran = [c["function"]["name"] for m in after for c in (m.get("tool_calls") or [])]
        results = [str(m.get("content") or "") for m in after if m.get("role") == "tool"]
        for pattern, plan in PLANS:
            if not re.search(pattern, said):
                continue
            for name, args in plan:
                if name not in ran:
                    call = {"id": f"call-{len(messages)}", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)}}
                    return {"role": "assistant", "content": None, "tool_calls": [call]}
            return {"role": "assistant", "content": " ".join(results) or "Done."}
        return {"role": "assistant", "content": "I can restart, scale, roll back, flush or resync. What's wrong?"}


class Plain:
    """The plain agent's side of the chat: what the page shows, and the messages waiting for it.
    The agent's own memory is in its process; this is only the screen."""

    def __init__(self) -> None:
        self.chat: list[dict] = []
        self.waiting: list[str] = []
        self.busy = False
        self.crash: str | None = None
        self.gen = 0                    # one per agent process: an old process's request gets nothing
        self.wake = asyncio.Event()

    def say(self, text: str, role: str = "assistant", kind: str | None = "status") -> None:
        self.chat.append({"role": role, "content": text, "kind": kind})

    def process_gone(self) -> None:
        """The process ended: what it was doing and what waited for it are lost."""
        self.busy, self.waiting = False, []
        self.gen += 1
        self.wake.set()

    def reset(self) -> None:
        self.chat, self.crash = [], None
        self.process_gone()

    def view(self, incident: str) -> dict:
        return {"messages": self.chat, "pending": None, "question": None, "thinking": self.busy,
                "run_id": "", "workflow_id": incident, "runs": []}


class Lab:
    """The processes behind the page: the ops agent (a Temporal Worker, or the plain agent.py),
    the Temporal UI, and a Temporal client."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.prod = Production()
        self.prod.reset(engine.mission.key)
        self.provider = Provider()
        self.provider.set(engine.mission.key in FLAKY)
        self.plain = Plain()
        self.lock = asyncio.Lock()
        self.stage: str | None = None
        self.worker: subprocess.Popen | None = None
        self.worker_kind: str | None = None   # "plain" (agent.py) or "temporal" (worker.py)
        self.worker_log: Path | None = None
        self.spare: tuple[subprocess.Popen, Path] | None = None  # see spawn_spare
        self.spares = 0
        self.ui: subprocess.Popen | None = None
        self.client: Client | None = None
        self.last_view: dict | None = None
        self.runs: list[str] = []
        self.deploy_message: str | None = None
        # The watchdog's view of the agent (see watchdog).
        self.view_failed_since: float | None = None
        self.healed = 0
        self.last_heal = 0.0
        self.agent_error: str | None = None
        # The TODO block as it was when its last Deploy failed: "ready" again only once it changes.
        self.failed_block: str | None = None
        # The TODO block as it was when it last deployed: unchanged since then means nothing new to Deploy.
        self.shipped_block: str | None = None
        # First boot: the Exercise is as shipped, so it is both the pristine copy and what's deployed.
        if not PRISTINE.exists():
            copy_source(EXERCISE, PRISTINE)
        if not DEPLOYED.exists():
            copy_source(EXERCISE, DEPLOYED)

    # --- processes -------------------------------------------------------------

    async def run(self, *cmd: str, cwd: Path = EXERCISE, timeout: int = 240, env: dict | None = None) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=cwd, env=env or ENV, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except TimeoutError:
            proc.kill()
            return 124, "timed out"
        return proc.returncode, out.decode(errors="replace")

    @property
    def worker_running(self) -> bool:
        return self.worker is not None and self.worker.poll() is None

    def stop_worker(self) -> None:
        if self.worker_running:
            if self.worker_kind == "plain":
                self.worker.kill()  # a crash: the plain agent gets no warning
                self.worker.wait(3)
            else:
                self.worker.terminate()
                try:
                    self.worker.wait(3)
                except subprocess.TimeoutExpired:
                    self.worker.kill()
        self.worker = None
        if self.worker_kind == "plain":
            self.plain.process_gone()

    def reap(self) -> None:
        """The plain agent died by itself: say why, as the last line of its traceback does."""
        if self.worker_kind != "plain" or self.worker is None or self.worker.poll() is None:
            return
        lines = []
        if self.worker_log is not None:
            lines = [l.strip() for l in self.worker_log.read_text(errors="replace").splitlines() if l.strip()]
        why = lines[-1] if lines else f"exit code {self.worker.returncode}"
        why = why.split(" - {")[0][:200]  # "openai.RateLimitError: Error code: 429 - {...}"
        self.worker = None
        self.plain.process_gone()
        self.plain.crash = why
        self.plain.say(f"ops-agent crashed. {why}", kind="error")
        self.engine.flag("crashed")

    def spawn_spare(self) -> None:
        """A Worker process that imports the libraries now and runs worker.py on "go" (warm_worker.py)."""
        python = EXERCISE / ".venv/bin/python"
        if not python.exists():
            return
        self.spares += 1
        path = Path(f"/tmp/hitl-worker-{self.spares}.log")
        log = open(path, "w")
        proc = subprocess.Popen([str(python), str(Path(__file__).parent / "warm_worker.py")], cwd=DEPLOYED,
                                env={**ENV, "AGENT_MODEL": MODEL}, stdin=subprocess.PIPE, stdout=log, stderr=log)
        self.spare = (proc, path)

    async def start_worker(self, fresh: bool = True) -> None:
        """Start the ops agent for this Mission: agent.py for a plain Mission, else the Temporal
        Worker. `fresh` is a new deployment; without it (Start after Stop) the plain agent keeps
        its progress file."""
        self.stage = "Starting the agent"
        self.agent_error = None
        self.stop_worker()
        subprocess.run(["pkill", "-f", "python worker.py"], check=False)
        plain = self.engine.mission.kind == "plain"
        script = "agent.py" if plain else "worker.py"
        self.plain.crash = None
        if plain and fresh:
            PROGRESS.unlink(missing_ok=True)
        if self.spare is None or self.spare[0].poll() is not None:
            self.spawn_spare()
        if self.spare is not None:
            self.worker, path = self.spare
            self.spare = None
            self.worker.stdin.write(f"go {script}\n".encode())
            self.worker.stdin.flush()
        else:  # no Exercise venv (a local run): start cold
            path = Path("/tmp/hitl-worker.log")
            log = open(path, "w")
            self.worker = subprocess.Popen(["uv", "run", "python", script], cwd=DEPLOYED,
                                           env={**ENV, "AGENT_MODEL": MODEL}, stdout=log, stderr=log)
        self.worker_kind, self.worker_log = ("plain" if plain else "temporal"), path
        for _ in range(600):
            if re.search("Worker connected|Agent ready", path.read_text(errors="replace")):
                Path("/tmp/hitl-worker.pid").write_text(str(self.worker.pid))  # for diagnostics and tests
                self.spawn_spare()  # ready for the next Deploy or Start Service
                return
            if self.worker.poll() is not None:
                break
            await asyncio.sleep(0.02)
        raise RuntimeError("The agent did not start. " + path.read_text(errors="replace")[-300:])

    async def start_ui(self) -> None:
        self.stage = "Starting the Temporal UI"
        if self.ui and self.ui.poll() is None:
            return
        subprocess.run(["pkill", "-f", "ui-server"], check=False)
        (UI_ROOT / "config").mkdir(parents=True, exist_ok=True)
        (UI_ROOT / "config/development.yaml").write_text(
            f"temporalGrpcAddress: {TEMPORAL}\nport: {UI_PORT}\npublicPath: /ui\nenableUi: true\n"
            "defaultNamespace: default\nrefreshInterval: 0s\n")
        log = open("/tmp/hitl-ui.log", "w")
        self.ui = subprocess.Popen(["ui-server", "--root", str(UI_ROOT), "--env", "development", "start"],
                                   cwd=UI_ROOT, env=ENV, stdout=log, stderr=log)
        async with httpx.AsyncClient() as http:
            for _ in range(60):
                try:
                    if (await http.get(f"http://127.0.0.1:{UI_PORT}/ui/api/v1/cluster-info")).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.5)
        raise RuntimeError("The Temporal UI can't reach Temporal. See /tmp/hitl-ui.log.")

    async def temporal(self) -> Client:
        if self.client is None:
            self.client = await Client.connect(TEMPORAL, data_converter=dataclasses.replace(
                temporalio.converter.default(), payload_codec=GameCodec(self.engine)))
        return self.client

    def start_tester(self) -> None:
        """The test dev server and the warm tester. A Deploy falls back to a cold pytest without them."""
        subprocess.run(["pkill", "-f", "hitl/tester.py"], check=False)
        subprocess.run(["pkill", "-f", f"start-dev --headless --port {TEST_TEMPORAL_PORT}"], check=False)
        subprocess.Popen(["temporal", "server", "start-dev", "--headless", "--port", TEST_TEMPORAL_PORT,
                          "--log-level", "never",
                          "--dynamic-config-value", "limit.historyCount.suggestContinueAsNew=40"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log = open("/tmp/hitl-tester.log", "w")
        subprocess.Popen([str(EXERCISE / ".venv/bin/python"), str(Path(__file__).parent / "tester.py"),
                          TESTER_SOCKET, f"127.0.0.1:{TEST_TEMPORAL_PORT}"], stdout=log, stderr=log)

    async def boot(self) -> None:
        subprocess.run(["pkill", "-f", "hitl/warm_worker.py"], check=False)
        self.start_tester()
        await self.start_ui()
        await self.start_worker()
        self.stage = None

    # --- the incident ------------------------------------------------------------

    def handle(self):
        wid = self.engine.incident()
        return self.client.get_workflow_handle(wid) if (wid and self.client) else None

    async def view(self) -> dict | None:
        """What the agent shows: its chat, the approval it waits on, its question. Cached while it's stopped."""
        if self.engine.mission.kind == "plain":
            return self.plain.view(f"incident-{4100 + self.engine.state.mission}") if self.plain.chat else None
        handle = self.handle()
        if handle is None:
            return None
        if self.worker_running:
            try:
                view = await asyncio.wait_for(handle.query("view"), 3)
                if view["run_id"] not in self.runs:
                    self.runs.append(view["run_id"])
                if len(self.runs) > 1 and self.engine.mission.key == "long":
                    self.engine.flag("continued")
                messages = view.get("messages") or []
                if (self.engine.mission.kind == "durable" and not view.get("thinking") and messages
                        and messages[-1].get("kind") == "reply"):
                    self.engine.flag("replied")
                self.last_view = {**view, "workflow_id": handle.id, "runs": self.runs}
                self.view_failed_since = None
            except Exception:
                self.view_failed_since = self.view_failed_since or time.monotonic()
        return self.last_view

    async def task_failure(self) -> str | None:
        """Why the agent's Workflow Tasks keep failing, if they do. A new Worker won't fix that."""
        handle = self.handle()
        desc = await handle.describe()
        raw = desc.raw_description
        if not raw.HasField("pending_workflow_task") or raw.pending_workflow_task.attempt < 2:
            return None
        message = None
        async for event in handle.fetch_history_events():
            if event.event_type == EventType.EVENT_TYPE_WORKFLOW_TASK_FAILED:
                message = event.workflow_task_failed_event_attributes.failure.message
        return message or "The agent's Workflow Task keeps failing."

    async def watchdog(self) -> None:
        """Keeps the agent moving. A Worker that stops answering, or a deadline that passed with
        nothing after it, gets a fresh Worker: Temporal kept the Workflow's place, so nothing is lost.
        The page says so. Not while the learner has the agent stopped, or something else is running.
        HITL_WATCHDOG=0 turns it off, to show a test what happens without it."""
        if os.environ.get("HITL_WATCHDOG") == "0":
            return
        while True:
            await asyncio.sleep(2)
            try:
                if self.lock.locked() or not self.worker_running or self.handle() is None:
                    continue
                stale = self.view_failed_since is not None and time.monotonic() - self.view_failed_since > 8
                deadline = ((self.last_view or {}).get("pending") or {}).get("deadline")
                late = bool(deadline) and (datetime.now(timezone.utc) - datetime.fromisoformat(deadline)).total_seconds() > 10
                if not (stale or late) or time.monotonic() - self.last_heal < 30:
                    continue
                self.agent_error = await self.task_failure()
                if self.agent_error:
                    continue
                print(f"watchdog: the agent is {'not answering' if stale else 'past a deadline'}; new Worker", flush=True)
                async with self.lock:
                    await self.start_worker()
                    self.stage = None
                self.healed += 1
                self.last_heal = time.monotonic()
                self.view_failed_since = None
            except Exception as e:  # noqa: BLE001 — the watchdog must outlive any one check
                print(f"watchdog: {e}", flush=True)

    @staticmethod
    async def incident_open(client: Client, wid: str) -> bool:
        try:
            return (await client.get_workflow_handle(wid).describe()).status == WorkflowExecutionStatus.RUNNING
        except Exception:
            return False

    @property
    def agent_busy(self) -> bool:
        """The agent is in the middle of something: an approval for Human in the Loop, else an incident."""
        kind = self.engine.mission.kind
        if kind == "plain":
            return self.plain.busy
        view = self.last_view or {}
        return bool(view.get("pending")) if kind == "hitl" else bool(view.get("thinking"))

    async def chat(self, text: str) -> dict:
        self.reap()
        if not self.worker_running:
            raise ValueError("The agent is stopped. Start the service first.")
        mission = self.engine.mission
        if mission.kind != "hitl" and self.prod.all_fixed:
            # Asked again after everything was fixed: the same bad deploy, once more.
            self.prod.reset(mission.key)
            self.engine.unflag("fixed", "replied")
        if mission.kind == "plain":
            self.plain.say(text, role="user", kind=None)
            self.plain.waiting.append(text)
            self.plain.busy = True
            self.plain.wake.set()
            self.engine.flag("chat2" if "chat" in self.engine.flags() else "chat")
            return {"ok": True}
        client = await self.temporal()
        wid = self.engine.incident()
        if wid is not None and not await self.incident_open(client, wid):
            # The incident ended (failed, terminated): chat opens a new one.
            wid, self.last_view, self.runs = None, None, []
        if wid is None:
            wid = self.engine.new_incident()
            await client.start_workflow(mission.workflow, {"model": MODEL, "history": []}, id=wid, task_queue=TASK_QUEUE)
        await client.get_workflow_handle(wid).execute_update("send", text)
        if mission.kind == "durable" and self.last_view:
            self.last_view["thinking"] = True  # until the next poll: Stop right now is mid-incident
        self.engine.flag("chat2" if "chat" in self.engine.flags() else "chat")
        return {"ok": True}

    # --- production ---------------------------------------------------------------------

    async def change(self, action: str, target: str) -> str:
        """Make one change to production. It takes a few seconds, and a repeat is counted."""
        prod, mission = self.prod, self.engine.mission
        service, note, result = FIXED.get(action, (target, "changed", f"{action} {target}: done."))
        if service == "price-cache" and not prod.cache_up:
            raise HTTPException(503, "price-cache:6379 is unreachable")
        plain = mission.kind == "plain"
        if plain:
            self.plain.say(f"{DOING.get(action, action)} {target}…")
        prod.services[service] = ["work", "changing…"]
        await asyncio.sleep(CHANGE_SECONDS.get(mission.key, 1.2))
        times = prod.applied[f"{action} {target}"] = prod.applied.get(f"{action} {target}", 0) + 1
        prod.fixed.add(service)
        if times > 1:
            again = f"{service} was {DID.get(action, 'changed')} {times} times."
            prod.services[service] = ["warn", f"{DID.get(action, 'changed')} {times}×"]
            self.engine.flag("duplicate")
            result = f"{result} {again}"
        else:
            prod.services[service] = ["ok", note]
        if plain:
            self.plain.say(result)
        if mission.kind != "hitl" and prod.all_fixed:
            self.engine.flag("fixed")
        return result

    async def decide(self, verdict: str) -> dict:
        if not self.worker_running:
            raise ValueError("Updates need a running Worker. Start the service first.")
        view = await self.view()
        pending = (view or {}).get("pending")
        if not pending:
            raise ValueError("Nothing is waiting for approval.")
        await self.handle().execute_update("decide", {"verdict": verdict, "approver": pending["approver"]})
        if pending["approver"] == "manager":
            self.engine.flag("escalated")
        # Another approval may follow (two keys): decided only once nothing is pending.
        await asyncio.sleep(0.6)
        still = ((await self.view()) or {}).get("pending")
        self.engine.flag("first_key" if verdict == "approve" and still else "decided")
        return {"ok": True}

    async def answer(self, choice: str) -> dict:
        if not self.worker_running:
            raise ValueError("Start the service first.")
        await self.handle().execute_update("answer", choice)
        if choice == "retry" and self.prod.cache_up:
            self.engine.flag("answered")
        elif choice != "retry":
            self.engine.flag("answered")
        return {"ok": True}

    async def flood(self) -> dict:
        """Three hours of incident log, as Updates with no LLM call, until Temporal suggests continue-as-new."""
        handle = self.handle()
        if handle is None:
            raise ValueError("Open the incident first.")
        self.stage = "Three hours pass"
        start = (await handle.query("view"))["run_id"]
        for i in range(120):
            hour, minute = 9 + (i * 3) // 60, (i * 3) % 60
            await handle.execute_update("note", f"{hour:02d}:{minute:02d} · {LOG[i % len(LOG)]}")
            if i % 5 == 4 and (await handle.query("view"))["run_id"] != start:
                break
        self.engine.flag("flooded")
        await self.view()
        return {"ok": True}

    async def set_worker(self, running: bool) -> dict:
        busy = self.agent_busy
        if running:
            await self.start_worker(fresh=False)
            if "stopped" in self.engine.flags():
                self.engine.flag("restarted")
        else:
            self.stop_worker()
            if busy:
                self.engine.flag("stopped")
        return {"ok": True}

    # --- deploys ------------------------------------------------------------------

    def merge(self, name: str, content: str) -> None:
        """Write only the TODO block of `content` into exercise/<name>."""
        todo = self.engine.mission.todo
        target = EXERCISE / name
        current = target.read_text().splitlines(keepends=True)
        edited = content.splitlines(keepends=True)
        if edited and not edited[-1].endswith("\n"):
            edited[-1] += "\n"
        try:
            s, e = todo_bounds(current, todo)
            es, ee = todo_bounds(edited, todo)
        except StopIteration:
            raise ValueError(f"Keep the '# {todo} start' and '# {todo} end' lines.")
        if edited[:es] != current[:s] or edited[ee + 1:] != current[e + 1:]:
            raise ValueError(f"Only the lines inside {todo} can change.")
        target.write_text("".join(current[:s] + edited[es:ee + 1] + current[e + 1:]))

    async def ship(self) -> dict:
        self.stage = f"Testing {self.engine.mission.todo}"
        # Only this Mission's tests: earlier TODOs are locked and already passed.
        code, out = await self.run("workshop-check", str(EXERCISE), self.engine.mission.check, "only",
                                   env={**ENV, "WARM_PYTEST": TESTER_SOCKET})
        if code != 0:
            message = out.strip().splitlines()[-1] if out.strip() else "The tests failed."
            message = message.removeprefix("FAIL: ")
            m = self.engine.mission
            if "TODO" not in message:  # an exception from inside a library: still say what to look at
                message += ("" if message.endswith((".", "!", "?")) else ".") + f" Check {m.todo} in {m.file}."
            self.deploy_message = message
            self.failed_block = todo_block(EXERCISE / m.file, m.todo)
            self.engine.record_deploy_failure()
            return {"ok": False, "message": self.deploy_message}
        self.stage = "Restarting the agent"
        copy_source(EXERCISE, DEPLOYED)
        self.failed_block = None
        self.shipped_block = todo_block(EXERCISE / self.engine.mission.file, self.engine.mission.todo)
        await self.start_worker()
        self.engine.record_deploy()
        self.deploy_message = None
        return {"ok": True}

    async def deploy(self) -> dict:
        """Test what the learner saved in VS Code. It reaches the agent only if it passes."""
        m = self.engine.mission
        if not m.todo:
            return {"ok": False, "message": "This Mission has no code to deploy."}
        if error := syntax_error(m.file, (EXERCISE / m.file).read_text()):  # no need to run tests on code Python can't read
            self.engine.record_deploy_failure()
            self.deploy_message = f"Line {error['line']} of {m.file}: {error['message']}"
            self.failed_block = todo_block(EXERCISE / m.file, m.todo)
            return {"ok": False, "message": self.deploy_message}
        return await self.ship()

    def code_state(self) -> dict:
        """What the page needs about the learner's file: the TODO's ask, a syntax error, and
        whether a saved change is ready to Deploy."""
        m = self.engine.mission
        if not m.todo:
            return {"ask": "", "syntax": None, "ready": False}
        path = EXERCISE / m.file
        try:
            error = syntax_error(m.file, path.read_text())
        except OSError:
            error = None
        now, shipped = todo_block(path, m.todo), todo_block(PRISTINE / m.file, m.todo)
        ask = " ".join(l.strip().lstrip("#").strip() for l in (shipped or "").splitlines() if l.strip().startswith("#"))
        changed = now is not None and now not in (shipped, self.failed_block, self.shipped_block)
        return {"ask": ask, "syntax": error, "ready": changed and error is None}

    async def apply_solution(self) -> None:
        """HQ writes the Solution's TODO block into the Exercise."""
        m = self.engine.mission
        self.stage = "HQ is patching your code"
        code, out = await self.run("workshop-solve", str(EXERCISE), str(SOLUTION), m.file, m.todo)
        if code != 0:
            raise RuntimeError(out.strip()[-300:])
        self.engine.record_patch()

    async def patch(self) -> dict:
        await self.apply_solution()
        return await self.ship()

    async def skip(self) -> dict:
        """Skip mission: HQ patches the TODO if it isn't deployed, then the game moves on.
        A stuck agent or a failing test never traps the learner here."""
        if not self.engine.deployed():
            await self.apply_solution()
        self.stage = "Restarting the agent"
        with contextlib.suppress(Exception):  # moving on must not depend on the agent
            await self.start_worker()
        self.engine.skip()
        if self.engine.state.mission == self.engine.last:
            return {"ok": True, "mission": self.engine.last}
        return await self.advance()

    async def advance(self) -> dict:
        handle = self.handle()
        if handle is not None:
            with contextlib.suppress(Exception):
                await handle.terminate("Incident closed")
        mission = self.engine.advance()
        self.enter()
        with contextlib.suppress(Exception):
            await self.right_agent()
        return {"ok": True, "mission": mission}

    async def right_agent(self) -> None:
        """A plain Mission starts its agent afresh. Any other needs a Temporal Worker: the one
        that is running, or a new one."""
        if self.engine.mission.kind == "plain" or not self.worker_running or self.worker_kind != "temporal":
            await self.start_worker()

    def enter(self) -> None:
        """A Mission begins: its broken production, an empty chat, and its LLM provider."""
        key = self.engine.mission.key
        self.prod.reset(key)
        self.provider.set(key in FLAKY)
        self.plain.reset()
        self.last_view, self.runs = None, []
        self.deploy_message, self.failed_block, self.shipped_block = None, None, None

    async def goto(self, mission: int) -> dict:
        """Instruqt opened this Mission's page. Close the last incident and load this one.
        Opening the page it is already on changes nothing, so a reload or a second setup run is safe."""
        if mission == self.engine.state.mission and mission not in self.engine.state.done:
            return {"ok": True, "mission": mission}
        handle = self.handle()
        if handle is not None and mission != self.engine.state.mission:
            with contextlib.suppress(Exception):
                await handle.terminate("Incident closed")
        self.engine.goto(mission)
        self.enter()
        await self.right_agent()
        return {"ok": True, "mission": mission}

    async def jump(self, mission: int) -> dict:
        """The learner picked a Mission by its number. HQ writes the TODO of every earlier
        Mission that isn't deployed, so the agent this Mission starts from works."""
        if mission not in self.engine.missions:
            raise ValueError(f"There is no Mission {mission}.")
        if mission == self.engine.state.mission:
            return {"ok": True, "mission": mission}
        patched = False
        for n in range(1, mission):
            m = self.engine.missions[n]
            if m.todo and not self.engine.deployed(n):
                self.stage = f"HQ is writing {m.todo} in {m.file}"
                code, out = await self.run("workshop-solve", str(EXERCISE), str(SOLUTION), m.file, m.todo)
                if code != 0:
                    raise RuntimeError(out.strip()[-300:])
                patched = True
        handle = self.handle()
        if handle is not None:
            with contextlib.suppress(Exception):
                await handle.terminate("Incident closed")
        self.engine.goto(mission)
        self.enter()
        if patched:
            copy_source(EXERCISE, DEPLOYED)
            await self.start_worker()
        else:
            await self.right_agent()
        return {"ok": True, "mission": mission}

    async def solve(self) -> dict:
        """Instruqt's Solve for me: HQ patches and deploys this Mission's TODO, and the Mission
        counts as done. The page stays on this Mission; the learner's Check moves them on."""
        if not self.engine.deployed():
            await self.apply_solution()
            result = await self.ship()
            if not result["ok"]:
                return result
        self.engine.skip()
        return {"ok": True, "mission": self.engine.state.mission}


LOG = ["Rolled checkout back to v1.4.2.", "Cleared the CDN cache for /checkout.", "Paged the payments team.",
       "Raised the DB pool from 40 to 80.", "Errors down to 0.4%. Watching.", "Customer support notified.",
       "Status page updated."]

engine = Engine(STATE)
lab = Lab(engine)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(act(lab.boot))
    dog = asyncio.create_task(lab.watchdog())
    yield
    task.cancel()
    dog.cancel()
    lab.stop_worker()
    if lab.spare is not None:
        lab.spare[0].kill()


app = FastAPI(title="Mission Control", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
# The Codec Server is called by the Temporal UI from the learner's browser.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
ui_http = httpx.AsyncClient(base_url=f"http://127.0.0.1:{UI_PORT}", timeout=30)


async def act(fn, *args):
    if lab.lock.locked():
        raise HTTPException(409, "Busy. One thing at a time.")
    async with lab.lock:
        try:
            await lab.temporal()
            return await fn(*args)
        except ValueError as e:
            return {"ok": False, "message": str(e)}
        except Exception as e:  # noqa: BLE001 — the learner sees it as a one-line message
            return {"ok": False, "message": str(e) or type(e).__name__}
        finally:
            lab.stage = None


class Text(BaseModel):
    text: str


class Choice(BaseModel):
    value: str


class Running(BaseModel):
    running: bool


class DeployBody(BaseModel):
    name: str
    content: str


class MissionBody(BaseModel):
    mission: int


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/state")
async def state():
    with contextlib.suppress(Exception):
        await lab.temporal()
    lab.reap()
    incident = await lab.view()
    return {**engine.view(), "stage": lab.stage, "busy": lab.lock.locked(), "worker": lab.worker_running,
            "incident": incident, "services": lab.prod.services, "cache_up": lab.prod.cache_up,
            "agent_busy": lab.agent_busy, "crash": lab.plain.crash,
            "flaky": lab.provider.flaky, "provider_errors": lab.provider.errors,
            "deploy_message": lab.deploy_message, "model": MODEL, "nav": NAV,
            "names": [m.name for m in engine.missions.values()],
            # The sandbox's clock: countdowns use it, not the learner's possibly different one.
            "now": datetime.now(timezone.utc).isoformat(), "healed": lab.healed, "agent_error": lab.agent_error,
            **lab.code_state()}


@app.get("/api/file")
async def file():
    m = engine.mission
    content = (EXERCISE / m.file).read_text()
    start, end = todo_bounds(content.splitlines(), m.todo) if m.todo else (0, 0)
    return {"name": m.file, "todo": m.todo, "content": content, "start": start, "end": end,
            "editable": not engine.deployed()}


@app.post("/api/chat")
async def chat(body: Text):
    return await act(lab.chat, body.text)


@app.post("/api/decide")
async def decide(body: Choice):
    return await act(lab.decide, body.value)


@app.post("/api/answer")
async def answer(body: Choice):
    return await act(lab.answer, body.value)


@app.post("/api/service")
async def service(body: Running):
    return await act(lab.set_worker, body.running)


@app.post("/api/cache")
async def cache(body: Running):
    lab.prod.cache_up = body.running
    lab.prod.services["price-cache"] = ["warn", "up · still stale"] if body.running else ["down", "unreachable"]
    if not body.running:
        engine.flag("broke")
    return {"ok": True}


@app.post("/api/flood")
async def flood():
    return await act(lab.flood)


@app.post("/api/deploy")
async def deploy():
    """Deploy what the learner saved in VS Code."""
    return await act(lab.deploy)


@app.post("/api/mission")
async def mission(body: MissionBody):
    """An Instruqt page's setup script: load this Mission."""
    if body.mission not in MISSIONS:
        raise HTTPException(400, "No such Mission.")
    return await act(lab.goto, body.mission)


@app.post("/api/jump")
async def jump(body: MissionBody):
    """A Mission's number box in the Mission panel."""
    return await act(lab.jump, body.mission)


@app.post("/api/solve")
async def solve():
    """An Instruqt page's Solve for me."""
    return await act(lab.solve)


@app.post("/api/hq")
async def hq():
    m = engine.mission
    return {"hint": m.hint, "can_patch": engine.can_patch(), "solution": m.solution if engine.can_patch() else None}


@app.post("/api/patch")
async def patch(force: bool = False):
    if engine.deployed():
        return {"ok": False, "message": "Nothing to patch in this Mission."}
    if not (force or engine.can_patch()):
        return {"ok": False, "message": "HQ patches after two failed Deploys. Try once more."}
    return await act(lab.patch)


@app.post("/api/flag")
async def flag(body: Text):
    if body.text not in PAGE_FLAGS:
        raise HTTPException(400, "Unknown flag.")
    engine.flag(body.text)
    return {"ok": True}


@app.post("/api/complete")
async def complete():
    try:
        engine.complete()
    except ValueError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True}


@app.post("/api/lint")
async def lint(body: DeployBody):
    """Python's own syntax check of the editor's file, as the learner types. No tests, no lock."""
    return {"error": syntax_error(body.name, body.content)}


@app.post("/api/skip")
async def skip_mission():
    return await act(lab.skip)


@app.post("/api/next")
async def next_mission():
    return await act(lab.advance)


# --- production, called by the agent's Activities ---------------------------------------

class ChangeBody(BaseModel):
    action: str
    target: str
    args: dict = {}
    key: str = ""


@app.post("/api/production/change")
async def production_change(body: ChangeBody):
    # Shielded: a change that started finishes, even if the agent that asked for it is gone.
    if not body.key:
        return {"result": await asyncio.shield(asyncio.ensure_future(lab.change(body.action, body.target)))}
    # A change with a key is made once. A repeat of the key gets the first one's result.
    task = lab.prod.keys.get(body.key)
    if task is None:
        task = lab.prod.keys[body.key] = asyncio.ensure_future(lab.change(body.action, body.target))
    try:
        return {"result": await asyncio.shield(task)}
    except HTTPException:
        lab.prod.keys.pop(body.key, None)  # it failed: the next try is a new one
        raise


@app.post("/api/production/page")
async def production_page(body: dict):
    lab.prod.pages.append(body.get("summary", ""))
    return {"result": "Paged the manager."}


@app.get("/api/production/status/{service}")
async def production_status(service: str):
    return {"result": lab.prod.status(service)}


# --- the plain agent's chat, called by service.py in the agent's process --------------------

class Started(BaseModel):
    remembered: int = 0
    resuming: bool = False


@app.post("/api/agent/started")
async def agent_started(body: Started):
    """A new agent process is up. What it remembers is what it read from its progress file."""
    p = lab.plain
    p.busy = body.resuming
    asked = any(m["role"] == "user" for m in p.chat)
    stopped = "stopped" in engine.flags()
    if body.resuming:
        p.say(f"ops-agent started. It read {body.remembered} messages from progress.json and carries on.")
        if stopped:
            engine.flag("resumed")
    elif asked and body.remembered == 0:
        p.say("ops-agent started with an empty memory. It knows nothing about this incident.")
        if stopped:
            engine.flag("forgot")
    elif asked:
        p.say(f"ops-agent started. It remembers {body.remembered} messages.")
    return {"gen": p.gen}


@app.get("/api/agent/next")
async def agent_next(gen: int):
    """The next chat message for the agent, held open until there is one."""
    p, deadline = lab.plain, time.monotonic() + 25
    while gen == p.gen and time.monotonic() < deadline:
        if p.waiting:
            return {"text": p.waiting.pop(0)}
        p.wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(p.wake.wait(), max(0.01, deadline - time.monotonic()))
    return Response(status_code=204)


@app.post("/api/agent/reply")
async def agent_reply(body: Text):
    lab.plain.say(body.text, kind="reply")
    lab.plain.busy = False
    engine.flag("replied")
    return {"ok": True}


# --- the pretend LLM provider ----------------------------------------------------------------

@app.post("/api/provider")
async def provider(body: Running):
    """The Control Panel's switch: running is a healthy provider, not running a flaky one."""
    lab.provider.set(not body.running)
    if not body.running:
        engine.flag("flaky")
    return {"ok": True}


def provider_error(status: int, kind: str, message: str) -> JSONResponse:
    if engine.mission.kind == "plain":
        lab.plain.say(f"LLM provider: {status} {message}")
    return JSONResponse({"error": {"message": message, "type": kind, "code": kind}}, status)


@app.post("/api/llm/v1/chat/completions")
async def llm(request: Request):
    body = await request.json()
    outcome = lab.provider.outcome()
    if outcome == "429":
        return provider_error(429, "rate_limit_exceeded", "Rate limit reached. Try again in a moment.")
    if outcome == "503":
        return provider_error(503, "server_error", "The model is overloaded.")
    if outcome == "timeout":
        if engine.mission.kind == "plain":
            lab.plain.say("LLM provider: no answer (timed out).")
        await asyncio.sleep(1.3)  # longer than the agent waits (llm.py: timeout of 1 second)
    message = Provider.answer(body.get("messages") or [])
    return {"id": f"chatcmpl-{lab.provider.calls}", "object": "chat.completion", "created": int(time.time()),
            "model": body.get("model", "ops-model"),
            "choices": [{"index": 0, "message": message,
                         "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


# --- the Temporal UI and the Codec Server -------------------------------------------------

@app.get("/ui")
async def ui_root():
    return RedirectResponse("ui/")


@app.api_route("/ui/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def ui(path: str, request: Request):
    """The Temporal Web UI, served from this origin so the page can frame it."""
    headers = {k: v for k, v in request.headers.items() if k.lower() not in {"host", "accept-encoding"}}
    upstream = await ui_http.request(request.method, f"/ui/{path}", params=request.query_params,
                                     headers=headers, content=await request.body())
    response = Response(upstream.content, status_code=upstream.status_code)
    for k, v in upstream.headers.multi_items():
        if k.lower() not in HOP_HEADERS:
            response.headers.append(k, v)
    return response


async def codec(request: Request, encode: bool) -> Response:
    """A Codec Server: the Temporal UI posts Payloads, this answers with them decoded (or encoded)."""
    payloads = json_format.Parse(await request.body(), Payloads())
    sealed = any(p.metadata.get("encoding") == b"binary/encrypted" for p in payloads.payloads)
    key = load_codec()
    result = await (key.encode(payloads.payloads) if encode else key.decode(payloads.payloads))
    if sealed and not encode and engine.mission.key == "seal":
        engine.flag("codec")
    return Response(json_format.MessageToJson(Payloads(payloads=result)), media_type="application/json")


@app.post("/codec/decode")
async def codec_decode(request: Request):
    return await codec(request, encode=False)


@app.post("/codec/encode")
async def codec_encode(request: Request):
    return await codec(request, encode=True)


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
