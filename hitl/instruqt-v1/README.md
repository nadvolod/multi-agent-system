# Classic Instruqt Track: `temporal-human-in-the-loop-python`

The same lab as `../instruqt/` (Instruqt 2.0), rebuilt for classic Instruqt so it can be
pushed with the classic `instruqt` CLI. One Challenge per Mission, and Mission Control
(the game, with VS Code and the Temporal UI inside it) fills the screen.

| Challenge | Setup | Check (first failure wins) | Solve (Skip) |
| --- | --- | --- | --- |
| 01 Mission 1 · Approve it | `hitl-mission load 1` | TODO 1 tests, Worker restarted mid-wait, Mission complete | `hitl-mission solve 1` |
| 02 Mission 2 · Nobody answered | `hitl-mission load 2` | TODO 2 tests, escalated to the manager, Mission complete | `hitl-mission solve 2` |
| 03 Mission 3 · Two keys | `hitl-mission load 3` | TODO 3 tests, both approvals given, Mission complete | `hitl-mission solve 3` |
| 04 Mission 4 · Target down | `hitl-mission load 4` | TODO 4 tests, the human answered the failure, Mission complete | `hitl-mission solve 4` |
| 05 Mission 5 · Long incident | `hitl-mission load 5` | TODO 5 tests, the Workflow continued as new, Mission complete | `hitl-mission solve 5` |
| 06 Mission 6 · Seal the chat | `hitl-mission load 6` | TODO 6 tests, the Temporal UI decoded a sealed message, Mission complete | `hitl-mission solve 6` |

`hitl-mission` (`../sandbox/bin/`) does what the 2.0 lab's `scripts/mission/*.sh` do. A
classic Check is one pass or fail with one message, so it runs the 2.0 task's three
conditions in order and reports the first one missing.

Track setup runs the 2.0 lab's `scripts/setup-lab.sh` from this repo's `main` branch, so
both versions start the same way: it overlays `main`'s game and scripts on the published
Sandbox Image, installs VS Code (code-server) and Caddy, mints the LLM key from
`TEMPORAL_LITELLM_BROKER_SECRET`, then starts everything. A change pushed to `main`
reaches new sandboxes of both versions without a Track push.

## Differences from the 2.0 lab

- Instructions are one line in a short strip under the game (`AssignmentBottom`, 20%),
  there only for Check and Skip. The game itself says what to do next.
- No chapters; the Challenges run in one list.
- One Check result per page instead of three ticked conditions.

## Push

From this folder: validate, push, pull (commit the ids it writes), then test, with the
classic `instruqt track` commands. The Track stays `maintenance: true` until a human
ships it. A push rewrites `track.yml` and each assignment's frontmatter (strips comments,
adds `checksum`); commit what it writes.
