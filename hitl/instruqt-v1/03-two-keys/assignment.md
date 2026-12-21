---
slug: two-keys
id: ya7ss6olmufn
type: challenge
title: Mission 3 · Two keys
teaser: 'A high-risk change needs two approvals: on-call, then the DB owner.'
notes:
- type: text
  contents: |-
    # What if one yes isn't enough?

    A bad migration corrupted orders-db. Rolling it back is risky enough that
    on-call and the DB owner must both approve, in that order.
tabs:
- id: fwz1kidjmuwn
  title: Mission Control
  type: service
  hostname: workshop
  path: /
  port: 8080
difficulty: intermediate
timelimit: 1200
enhanced_loading: null
---

**Mission 3 · Two keys.** Follow the glowing ring in Mission Control. Write your code in **VS Code**, **save it (Ctrl+S, or ⌘S on a Mac)**, then press **Deploy**. Click **Check** when the Mission shows ✓, or **Skip** to have HQ deploy the fix.
