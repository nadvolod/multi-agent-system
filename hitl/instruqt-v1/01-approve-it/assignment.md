---
slug: approve-it
id: tyrvnea16mvy
type: challenge
title: Mission 1 · Approve it
teaser: Make the agent wait for your approval, even while its Worker is down.
notes:
- type: text
  contents: |-
    # The agent asks first

    An AI agent that can change production needs a human in the loop. On
    Temporal, the waiting, the timeouts and the retries are durable, so the
    agent never forgets what it asked or what you answered.

    **Author:** [Nikolay Advolodkin](https://www.linkedin.com/in/nikolayadvolodkin/), Staff Developer Advocate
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
enhanced_loading: null
---

**Mission 1 · Approve it.** Follow the glowing ring in Mission Control. Write your code in **VS Code**, **save it (Ctrl+S, or ⌘S on a Mac)**, then press **Deploy**. Click **Check** when the Mission shows ✓, or **Skip** to have HQ deploy the fix.
