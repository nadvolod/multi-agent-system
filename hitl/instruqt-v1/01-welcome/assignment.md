---
slug: welcome
id: x02nznybqxni
type: challenge
title: Welcome to Mission Control
teaser: Meet the ops agent, the screen you'll work in, and how each Mission is checked.
notes:
- type: text
  contents: |-
    # The agent asks first

    An AI agent that can change production needs a human in the loop. On
    Temporal, the waiting, the timeouts and the retries are durable, so the
    agent never forgets what it asked or what you answered.

    **Author:** [Nikolay Advolodkin](https://www.linkedin.com/in/nikolayadvolodkin/), Staff Developer Advocate
tabs:
- id: xv2bknyhv1qa
  title: Mission Control
  type: service
  hostname: workshop
  path: /
  port: 8080
difficulty: intermediate
timelimit: 600
lab_config:
  custom_layout: '{"root":{"children":[{"leaf":{"tabs":["xv2bknyhv1qa","assignment","feedback"],"activeTabId":"xv2bknyhv1qa","size":100}}],"orientation":"Horizontal"}}'
enhanced_loading: null
---

# Human in the Loop

An AI ops agent, built with the OpenAI Agents SDK on Temporal, works production
incidents. It can change production, and **you** decide what it may do. Each
Mission adds one Temporal pattern to its code, and each Mission is its own page
here, with its own **Check**.

# Your tabs

[button label="Mission Control" background="#444CE7"](tab-0) is the whole lab:

- **Ops agent**: chat with the agent. Suggested messages appear above the
  input; click one to send it.
- **Production**: the services the agent changes, and the agent's **Worker**.
  **Stop** and **Start** it to crash-test the agent.
- **Approvals**: the agent asks here before any risky change. **Approve** or
  **Reject** it.
- **VS Code**: the Exercise. Write each TODO here and save.
- **Temporal UI**: the real Temporal Web UI, where the agent's Workflow and
  its history live.
- **Deploy**: runs your tests, and restarts the agent's Worker with your code
  only if they pass.

Follow the glowing ring: it always shows the next thing to do.

Click **Check** to start Mission 1.

---

**Please share your feedback so we can make better content for you.** The
**Feedback** tab takes a few seconds, and it is the only way we find out which
parts of this landed.
