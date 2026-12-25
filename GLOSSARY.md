# Workshop labs

The hands-on labs of "Engineering Production-Ready Multi-Agent LLM Systems" and the way a
learner gets into them. The words here are the ones the labs, their scripts and their
pages use.

## Language

### The lab

**Lab**:
One hands-on unit of the workshop that a learner works through in their own Sandbox. Human in the Loop is a Lab.
_Avoid_: Module, exercise (an Exercise is the code inside a Lab)

**Mission**:
One step of a Lab with a situation, a goal and one TODO to write. Human in the Loop has six, done in order.
_Avoid_: Challenge, level, task, page

**Mission Control**:
The single screen a learner works in: the ops agent's chat, Production, Approvals, VS Code and the Temporal UI.
_Avoid_: The game UI, dashboard

**Mission bar**:
The row at the top of Mission Control that names the Mission and its goal and moves the learner on.

**Exercise**:
The Lab's code as the learner receives it, with the TODOs unwritten.
_Avoid_: Starter code

**Solution**:
The Lab's code with every TODO written.

**Deploy**:
The learner's request to test the code they saved and, if it passes, run the agent on it.
_Avoid_: Check, submit, run

**Hint**:
HQ's one-line nudge for the current Mission's TODO.

**Solve for me**:
HQ writes and deploys the current Mission's TODO from the Solution, and the Mission counts as complete.
_Avoid_: Skip, patch

**HQ**:
The Lab's voice when it helps the learner: it gives Hints and solves a Mission for them.

### Where a lab runs

**Sandbox**:
One learner's private, running copy of a Lab. Nobody else can reach it.
_Avoid_: Environment, VM, instance

**Sandbox Image**:
The container image every Sandbox starts from, with the Lab's tools and code already in it.

**Codespace**:
A Sandbox that GitHub runs on the learner's own GitHub account. This is where learners run a Lab.

**Track**:
A Lab packaged for Instruqt, where each Mission is a Challenge. Kept as the fallback for the January 2027 session only.

**Challenge**:
Instruqt's name for one page of a Track. Say Mission unless you mean the Instruqt page itself.
