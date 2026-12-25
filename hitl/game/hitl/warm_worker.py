"""A spare agent Worker that has already paid for its imports.

    <exercise>/.venv/bin/python warm_worker.py      (cwd: the Exercise)

Importing temporalio and the OpenAI Agents SDK takes a second or two, which a
Deploy or Start Service would otherwise wait on. The game keeps one of these
ready: it imports the libraries, then waits for a line on stdin. On "go" it runs
the learner's worker.py (or the script named after "go"), importing their code fresh at that moment, so it always
runs what was just deployed. Until then a SIGTERM simply ends it.
"""

import os
import runpy
import sys

import agents  # noqa: F401  # the slow imports, paid while nobody waits
import temporalio.client  # noqa: F401
import temporalio.contrib.openai_agents  # noqa: F401
import temporalio.worker  # noqa: F401

# "go" runs worker.py; "go agent.py" runs the plain agent of the Lab's first Missions.
line = sys.stdin.readline().split()
if line[:1] == ["go"]:
    script = line[1] if len(line) > 1 else "worker.py"
    sys.path.insert(0, os.getcwd())
    sys.argv = [script]
    runpy.run_path(script, run_name="__main__")
