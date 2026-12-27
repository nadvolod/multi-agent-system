# The Lab: durable AI agents with a human in the loop (Python)

**Level:** Advanced. Requires Temporal Essentials.
**Duration:** about 90 minutes: eleven Missions, played in order on one screen.
**Runs in:** GitHub Codespaces (`.devcontainer/`). Instruqt is the fallback and runs
only Missions 6 to 11.

An AI ops agent works production incidents. The learner builds it in plain Python,
breaks it, patches it by hand, then runs it on Temporal and becomes the human in its
loop: every change to production needs their yes.

| Mission | The learner | TODO | What it shows |
|---|---|---|---|
| 1 Build | writes the agent's step, asks it to fix a bad deploy | `step` in `agent.py` | an agent is a loop around a model |
| 2 Break | stops the agent mid-incident, makes the LLM provider flaky | none | a crash loses its memory, one 429 kills it |
| 3 Retry | writes a retry with backoff | `ask_model` in `agent.py` | the agent survives 429s, 503s and timeouts |
| 4 Resume | writes a progress file, stops the agent mid-change, starts it | `checkpoint` and `restore` in `agent.py` | it resumes, but someone must start it and one change runs twice |
| 5 Durable | runs the change as an Activity, stops the Worker mid-incident | `run_tool` in `durable.py` | Temporal retries and resumes; the change's key stops a repeat |
| 6 Approve it | asks for a restart, stops and starts the agent mid-wait, approves | `wait_condition` until the `decide` Update | Workflow Execution Update Accepted |
| 7 Nobody answered | waits out a 20 s approval, approves as the manager | `APPROVAL_TIMEOUT` | Timer Fired, then the `page_manager` Activity |
| 8 Two keys | approves a rollback as on-call, then as the DB owner | approval levels by blast radius | two Updates, two approvers |
| 9 Target down | takes the cache offline, approves a flush, fixes the cache, says retry | `ask` the human on `ActivityError` | Activity Task Failed after 3 attempts |
| 10 Long incident | opens an incident log, simulates three hours | `continue_as_new` with the messages | Workflow Execution Continued As New |
| 11 Seal the chat | pastes a password, seals the chat, connects the Codec Server | `payload_codec=EncryptionCodec()` | `binary/encrypted`, then readable through `/codec` |

Missions 1 to 4 use the plain agent, Mission 5 the durable agent, and Missions 6 to 11
the Human in the Loop agent (`workflow.py`, `codec.py`).

- **The plain agent** (`agent.py`, with `llm.py`, `production.py` and `service.py`) is one
  process with no Temporal. Stop kills it, and what it knew goes with it.
- **The LLM provider** in Missions 1 to 5 is a pretend OpenAI-compatible endpoint the game
  serves under `/api/llm`. It plays a model that knows the runbook, and the `llm-provider`
  switch in Production makes it fail in a fixed order: 429, 503, ok, timeout, ok.
- **Production** counts how often each change is made, so a repeated change shows.
- **The durable agent** (`durable.py`) is the same loop as a Workflow on the same Worker.
- **The Human in the Loop agent** is built with the OpenAI Agents SDK on Temporal.

Two leftovers from when Human in the Loop was the whole Lab:

- **TODO numbers.** In `workflow.py` and `codec.py` the TODOs of Missions 6 to 11 are still
  labelled TODO 1 to 6, because the Instruqt fallback's instructions use those numbers.
- **Instruqt.** It shows the same six Missions as Missions 1 to 6. `HITL_NAV=game`, set by
  `.devcontainer/start-lab.sh`, is what turns on the full eleven.

The screen is a split view: one column on the left, and on the right VS Code and the real
Temporal Web UI as tabs.

- **Mission panel** (gold, top left) names the Mission and its goal, with Hint, Solve for me
  and Next mission. Its numbered boxes go to any Mission; going past unfinished Missions
  has HQ write their TODOs. Instruqt hides this panel and uses its own Check.
- **Production** (teal) and **Approvals** (rose) sit side by side under it. Production shows
  the pretend system the agent changes, including the agent's own service with Stop and
  Start, plus the Mission's switch. Approvals are the learner's.
- **Ops agent** (lime) is the chat, below them.
- **Temporal** (indigo) is the standalone `ui-server`, served by the game from
  its own origin under `/ui`, so coach marks can point inside it.

Every Mission opens with a briefing card: the situation and the goal, which
stays pinned at the top. Coach marks (`static/coach.js`) put a ring on the one
thing to do next with a bare instruction ("Approve the restart."). **Hint**
gives the TODO's hint; after two failed Deploys **Patch it for me** runs
`workshop-solve`.

## What is real

Everything runs in the Sandbox: a Temporal dev server, the Temporal UI, the
learner's Worker, and an LLM.

- **The LLM.** On Instruqt, setup mints a per-learner LiteLLM key with a $5
  budget (the same broker and secret as the AI agents Track). Without a key the
  game runs `model.py`'s scripted model, which picks the same tools, and says
  so in the HUD. Tests and the playthrough always use the scripted model.
- **Approvals** are Updates (`decide`, `answer`). The agent waits with
  `workflow.wait_condition`, so stopping its Worker loses nothing.
- **Mission 7's timeout** is a real 20 s Timer; a dev server can't skip time.
- **Mission 10** sends incident log lines as `note` Updates (no LLM call). The
  dev server starts with `limit.historyCount.suggestContinueAsNew=150`, so
  Temporal suggests continue-as-new within seconds.
- **Production** is served by the game under `/api/production`. The agent's
  Activities change it, and a price-cache taken offline really fails them.

## Layout

```
exercise/, solution/   the agents: agent.py, durable.py, workflow.py, codec.py, activities.py,
                       model.py (scripted LLM), worker.py; tests/ gate each Mission
game/
  hitl/engine.py       Missions, proof, patching, incidents (pure, unit-tested)
  hitl/server.py       FastAPI on 8080: the Worker, the Temporal UI (/ui), production
                       (/api/production), chat and approvals, Deploy, a Codec Server (/codec)
  hitl/static/         the one view: index.html, game.css, game.js (Missions and steps), coach.js
  solve.py             Skip: plays every Mission through the API
  playthrough.py       plays all six Missions in Chrome by following the coach marks
sandbox/
  Dockerfile           the Sandbox Image: Temporal CLI, ui-server, both code trees, the game
  bin/                 workshop-check, workshop-solve, start-dev-server, stop-app, start-hitl
instruqt/              Instruqt 2.0 lab: one page per Mission, game on top, instructions below
instruqt-v1/           classic Track: one Challenge per Mission, same game and setup
```

## Prove it

From the repo root:

```bash
(cd workshops/human-in-the-loop/solution && uv run pytest)   # Solution is proven
(cd workshops/human-in-the-loop/game && uv run pytest)       # game rules
scripts/test-checks.sh workshops/human-in-the-loop           # every Deploy gate fails, then passes
scripts/verify-content.sh

docker buildx build -f workshops/human-in-the-loop/sandbox/Dockerfile \
  -t hitl-python-sandbox:local --load workshops/human-in-the-loop
```

To play it end to end in Chrome, start a fresh sandbox with port 8080 published
on 8090, run track setup, then:

```bash
uv run --with playwright python workshops/human-in-the-loop/game/playthrough.py \
  http://127.0.0.1:8090 /tmp/hitl-shots --wrong-first
```

## Publish

```bash
cd workshops/human-in-the-loop
docker buildx build --platform linux/amd64 --build-arg PROVE=0 -f sandbox/Dockerfile \
  -t ghcr.io/nadvolod/hitl-python-sandbox:latest --push .
# Make the GHCR package public, then pin config.yml's image to the digest:
docker buildx imagetools inspect ghcr.io/nadvolod/hitl-python-sandbox:latest --format "{{.Manifest.Digest}}"

cd instruqt
instruqt track push     # first push creates the track and writes its ids; commit them
instruqt track test
```

The track stays `maintenance: true` until a human ships it.

## Known issues

- The LiteLLM broker issues keys per Track. If it doesn't know
  `temporal-human-in-the-loop-python` yet, setup falls back to the scripted
  model. Register the Track with the broker before shipping.
- A real LLM may phrase things its own way, or pick no tool. The chat chips are
  worded so the right tool is the obvious choice.
- Coach marks find Temporal UI rows and buttons by their text and accessible
  names. Bumping `UI_SERVER_VERSION` can rename them; `playthrough.py` checks
  every coach mark, so run it after a bump.
- One demo key is committed on purpose: the hardcoded key in `codec.py`.
