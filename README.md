<p align="center">
  <img src="assets/header.svg" alt="Engineering Production-Ready Multi-Agent LLM Systems" width="100%">
</p>

> [!TIP]
> **In a codespace right now?** [**Open Mission Control →**](http://localhost:8080/) The Lab runs there, in a new browser tab.

> [!NOTE]
> **This workshop is in content development.** Labs, code and docs here change often until the live session.

## Join the live workshop

|  |  |
|---|---|
| **When** | Saturday, 16 January 2027 · 9:30 AM to 1:30 PM EST (14:30 to 18:30 UTC) |
| **Where** | Online, 4 hours, hands-on |
| **Instructor** | Nikolay Advolodkin, Staff Developer Advocate at Temporal |
| **Tickets** | [Register on Eventbrite](https://www.eventbrite.co.uk/e/engineering-production-ready-multi-agent-llm-systems-tickets-2005869981110?aff=Nikolay&discount=NIKOLAY20) (the link includes code `NIKOLAY20`) |

<p align="center">
  <a href="https://www.eventbrite.co.uk/e/engineering-production-ready-multi-agent-llm-systems-tickets-2005869981110?aff=Nikolay&discount=NIKOLAY20"><b>Save your seat →</b></a>
</p>

## What you'll build

Reliable multi-agent LLM systems in Python on Temporal: durable execution, agent
orchestration, and a human who approves before an agent changes production.

## Open the lab

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/nadvolod/multi-agent-system)

The button starts the Lab in a codespace on your own GitHub account: nothing to install,
and a free account's monthly allowance covers it.

1. Choose **Create codespace** and wait a minute or two. An editor opens, showing this page.
2. Click **Open Mission Control** at the top of this page. The Lab opens in a new browser tab.

If the link does not open, use the **Ports** panel at the bottom of the editor and click
the address next to **Mission Control**.

Delete the codespace when you finish, at [github.com/codespaces](https://github.com/codespaces),
so it stops using your allowance.

## The Lab

One Lab of eleven Missions, on one screen. You build an AI ops agent in plain Python,
break it, patch it by hand, then run it on Temporal and put a human in its loop.

| Missions | What you do |
|---|---|
| 1. Build | Write the step that makes a script an agent: ask the model, run the tool it picks, repeat. |
| 2. Break | Stop the agent mid-incident and make its LLM provider fail. Watch what is lost. |
| 3. Retry, 4. Resume | Fix it by hand: a retry with backoff, then a progress file. See the gaps that stay open. |
| 5. Durable | Run the same loop as a Temporal Workflow. Repeat the failures: it finishes, and no change is made twice. |
| 6 to 11. Human in the Loop | Approvals, timeouts, two approvers, failed actions, long incidents, encrypted chat. |

## In this repo

| Folder | What's in it |
|---|---|
| [`hitl/`](hitl/) | The Lab: its Exercise and Solution, the Mission Control game, and the Sandbox Image |
