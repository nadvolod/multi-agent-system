## Mission 1 · Approve it

**Goal:** payments-api is down. Let the agent restart it, but only after you approve, even if its Worker stops while it waits.

**1.** In **VS Code**, fill **TODO 1** in `workflow.py` → `approve()`: wait with `workflow.wait_condition` until the `decide` Update sets `self.decision`, with `timeout=APPROVAL_TIMEOUT`. Save. **2.** **Deploy**. **3.** Ask the agent to fix payments-api, **Stop** its Worker while it waits, **Start** it, then **Approve**.

<instruqt-task id="approve_it"></instruqt-task>
