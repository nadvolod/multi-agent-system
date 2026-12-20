# Human in the Loop

An AI ops agent, built with the OpenAI Agents SDK on Temporal, works production incidents. It can change production, and **you** decide what it may do. Each Mission adds one Temporal pattern to its code, and each Mission is one page here, with its own **Check**.

## Your tabs

**Mission Control** is the whole lab, above this panel:

- **Ops agent**: chat with the agent. Suggested messages appear above the input; click one to send it.
- **Production**: the services the agent changes, and the agent's **Worker**. **Stop** and **Start** it to crash-test the agent.
- **Approvals**: the agent asks here before any risky change. **Approve** or **Reject** it.
- **VS Code**: the Exercise. Write each TODO here and save.
- **Temporal UI**: the real Temporal Web UI, where the agent's Workflow and its history live.
- **Deploy**: runs your tests, and restarts the agent's Worker with your code only if they pass.

Follow the glowing ring: it always shows the next thing to do.

Click **Next** to start Mission 1.
