---
slug: approve-it
id: tyrvnea16mvy
type: challenge
title: Mission 1 · Approve it
teaser: Make the agent wait for your approval, even while its Worker is down.
notes:
- type: text
  contents: |-
    # What happens when the agent's Worker dies mid-approval?

    The agent asked to restart payments-api and is waiting for your yes. Its
    Worker crashes. Does the request survive?
tabs:
- id: s8fg69uoybkp
  title: Mission Control
  type: service
  hostname: workshop
  path: /
  port: 8080
difficulty: intermediate
timelimit: 1200
lab_config:
  custom_layout: '{"root":{"children":[{"leaf":{"tabs":["s8fg69uoybkp","assignment","feedback"],"activeTabId":"s8fg69uoybkp","size":100}}],"orientation":"Horizontal"}}'
enhanced_loading: null
---

# Mission 1 · Approve it

**Goal:** payments-api is down. Let the agent restart it, but only after you
approve, even if its Worker stops while it waits.

- [ ] In [button label="Mission Control" background="#444CE7"](tab-0), open
  **VS Code** and fill **TODO 1** in `workflow.py` → `approve()`: wait with
  `workflow.wait_condition` until the `decide` Update sets `self.decision`,
  with `timeout=APPROVAL_TIMEOUT`. Save.
- [ ] Press **Deploy**. Your tests run first.
- [ ] Ask the agent to fix payments-api. While it waits, **Stop** its Worker
  in **Production**, **Start** it again, then **Approve** the card.

Click **Check** when the Mission shows ✓. It checks three things, in order:

1. TODO 1 waits for the `decide` Update, with `timeout=APPROVAL_TIMEOUT`.
2. The agent kept waiting while its Worker was stopped.
3. You approved the restart, and payments-api is back up.

Stuck? Click **Skip** below this panel: HQ deploys the fix for you, and you keep your other TODOs.

---

**Please share your feedback so we can make better content for you.** The
**Feedback** tab takes a few seconds, and it is the only way we find out which
parts of this landed.
