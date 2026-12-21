---
slug: seal-the-chat
type: challenge
title: Mission 6 · Seal the chat
teaser: "Temporal stores only ciphertext, and your team can still read it."
notes:
- type: text
  contents: |-
    # What happens when someone pastes a password into the chat?

    Temporal stores every message the agent sees. Encrypt them in your Worker,
    then let your team read them in the Temporal UI through a Codec Server.
tabs:
- title: Mission Control
  type: service
  hostname: workshop
  path: /
  port: 8080
difficulty: intermediate
timelimit: 1200
---

**Mission 6 · Seal the chat.** Follow the glowing ring in Mission Control. Write your code in **VS Code**, **save it (Ctrl+S, or ⌘S on a Mac)**, then press **Deploy**. Click **Check** when the Mission shows ✓, or **Skip** to have HQ deploy the fix.
