## Mission 2 · Nobody answered

**Goal:** search is overloaded and on-call is asleep. If nobody approves in 20 seconds, the agent escalates to the manager instead of waiting forever.

**1.** In **VS Code**, set **TODO 2** in `workflow.py`: `APPROVAL_TIMEOUT` becomes `timedelta(seconds=20)`. Save. **2.** **Deploy**. **3.** Send the request and let on-call's 20 seconds run out, then **Approve** as the manager and open the timeout in the **Temporal UI**.

<instruqt-task id="nobody_answered"></instruqt-task>

<instruqt-completion></instruqt-completion>
