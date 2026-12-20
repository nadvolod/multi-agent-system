"""A warm pytest for the game's Deploy, so a Mission's tests take about a second.

    <exercise>/.venv/bin/python tester.py <socket> <temporal-address>

A cold `pytest` spends most of its time importing temporalio and the OpenAI
Agents SDK and starting a Temporal dev server. This process pays that once: it
imports the libraries (never the learner's code) and the game keeps a test dev
server running. Each request forks a child that imports the learner's code
fresh, runs pytest, and exits.

Fork-safe because nothing here starts a thread or the Temporal runtime: both
are created lazily, in the child, by the first client connect.

workshop-check talks to it through WARM_PYTEST (one JSON line in, the exit code
out). The Track's Check never does: it runs a plain, cold pytest.
"""

import json
import os
import signal
import socket
import sys

import agents  # noqa: F401  # the slow imports, paid once
import pytest
import pytest_asyncio  # noqa: F401
import temporalio.client  # noqa: F401
import temporalio.contrib.openai_agents  # noqa: F401
import temporalio.testing  # noqa: F401
import temporalio.worker  # noqa: F401


def run(request: dict) -> int:
    pid = os.fork()
    if pid == 0:
        code = 3
        try:
            signal.alarm(170)  # a Workflow that waits forever must not hang the Deploy
            os.chdir(request["dir"])
            sys.path.insert(0, request["dir"])
            log = os.open(request["log"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            os.dup2(log, 1)
            os.dup2(log, 2)
            code = int(pytest.main(request["args"]))
        finally:
            os._exit(code)
    _, status = os.waitpid(pid, 0)
    code = os.waitstatus_to_exitcode(status)
    return 124 if code < 0 else code  # killed by the alarm: workshop-check's "timed out"


def main() -> None:
    path, temporal = sys.argv[1], sys.argv[2]
    os.environ["TEMPORAL_TEST_ADDRESS"] = temporal  # the tests' env fixture connects here
    if os.path.exists(path):
        os.unlink(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen()
    while True:
        conn, _ = server.accept()
        with conn:
            try:
                request = json.loads(conn.makefile().readline())
                conn.sendall(f"{run(request)}\n".encode())
            except Exception as e:  # noqa: BLE001 — the caller falls back to a cold pytest
                conn.sendall(f"ERR {e}\n".encode())


if __name__ == "__main__":
    main()
