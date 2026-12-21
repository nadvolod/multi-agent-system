---
slug: nobody-answered
id: u1mepbfsppcn
type: challenge
title: Mission 2 · Nobody answered
teaser: Escalate to the manager when on-call doesn't answer in time.
notes:
- type: text
  contents: |-
    # What happens when nobody answers?

    On-call is asleep. Without a timeout the agent waits forever, and search
    stays overloaded.
tabs:
- id: bxyavtjjc7b6
  title: Mission Control
  type: service
  hostname: workshop
  path: /
  port: 8080
difficulty: intermediate
timelimit: 1200
lab_config:
  custom_layout: '{"root":{"children":[{"leaf":{"tabs":["bxyavtjjc7b6","assignment","feedback"],"activeTabId":"bxyavtjjc7b6","size":100}}],"orientation":"Horizontal"}}'
enhanced_loading: null
---

# Mission 2 · Nobody answered

**Goal:** search is overloaded and on-call is asleep. If nobody approves in 20
seconds, the agent escalates to the manager instead of waiting forever.

- [ ] In [button label="Mission Control" background="#444CE7"](tab-0), open
  **VS Code** and set **TODO 2** in `workflow.py`: `APPROVAL_TIMEOUT` becomes
  `timedelta(seconds=20)`. Save.
- [ ] Press **Deploy**.
- [ ] Send the request and let on-call's 20 seconds run out, then **Approve**
  as the manager and open the timeout in the **Temporal UI**.

Click **Check** when the Mission shows ✓. It checks three things, in order:

1. TODO 2 gives each approver 20 seconds.
2. On-call's timer ran out, and you approved as the manager.
3. You opened the timeout in the Temporal UI, and the Mission is complete.

Stuck? Click **Skip** below this panel: HQ deploys the fix for you, and you keep your other TODOs.

---

**Please share your feedback so we can make better content for you.** The
**Feedback** tab takes a few seconds, and it is the only way we find out which
parts of this landed.
