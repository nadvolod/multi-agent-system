# Human in the Loop on Instruqt 2.0 (preview)

Missions 1 and 2 of the Human in the Loop game as an Instruqt 2.0 lab, in the one-screen
layout planned for the multi-agent workshop:

- **Mission Control** (the game) fills the top of the screen: the ops agent's chat on the
  left, Production and Approvals beside it, and **VS Code** and the **Temporal UI** on the
  right, with **Deploy** above the code.
- Each Mission is its own page in a short row underneath, with its own **Check** and
  **Solve for me**. The page's setup loads that Mission into the game.

## Try it

1. In Instruqt 2.0, create a lab from GitHub: repository `nadvolod/multi-agent-system`,
   branch `instruqt-v2-hitl`, directory `/hitl/instruqt`.
2. Start it. Setup takes a few minutes the first time: it fetches this branch's game,
   installs VS Code (code-server) and Caddy on the published Sandbox Image, then starts
   everything.
3. The agent runs the scripted model until the team secret is set up: see the `secret`
   block at the end of `main.hcl`.

Locally, without Instruqt: `instruqt lab format` and `instruqt lab validate` in this folder.

## How it fits together

| Piece | Where |
| --- | --- |
| Lab, chapter, pages, setup | `main.hcl`, `pages.hcl`, `instructions/` |
| Container (published image, 6 GB) | `sandbox.hcl` |
| One service tab on 8080, two-row layouts | `tabs.hcl`, `layouts.hcl` |
| Checks and Solve for me per Mission | `tasks.hcl`, `scripts/mission/` |
| Caddy: game on `/`, VS Code on `/code` | `../sandbox/Caddyfile` |
| VS Code settings (basedpyright, Ruff on save) | `../sandbox/code-server/settings.json` |
| Game API Instruqt calls | `POST /api/mission`, `POST /api/solve`, `GET /api/state` |

Deploy tests what the learner saved in VS Code (`exercise/`). Only code that passes is
copied to `/root/.hitl/deployed`, which is what the agent's Worker runs, so a half-written
save never breaks the agent.

To bake VS Code and Caddy into the image instead of installing them at setup, rebuild with
`../sandbox/Dockerfile` (build context: `hitl/`) and update the digest in `sandbox.hcl`.
