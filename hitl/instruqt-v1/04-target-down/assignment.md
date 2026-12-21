---
slug: target-down
id: ykb0sxjzvrky
type: challenge
title: Mission 4 · Target down
teaser: When an action fails, the agent asks you what to do instead of giving up.
notes:
- type: text
  contents: |-
    # What happens when the fix itself fails?

    Prices are stale and the price cache is flaky. When the flush keeps failing,
    the agent should stop and ask you: retry, skip or abort?
tabs:
- id: coep5sg4z9we
  title: Mission Control
  type: service
  hostname: workshop
  path: /
  port: 8080
difficulty: intermediate
timelimit: 1200
enhanced_loading: null
---

**Mission 4 · Target down.** Follow the glowing ring in Mission Control. Write your code in **VS Code**, **save it (Ctrl+S, or ⌘S on a Mac)**, then press **Deploy**. Click **Check** when the Mission shows ✓, or **Skip** to have HQ deploy the fix.
