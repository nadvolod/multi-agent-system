"""Skip: play every remaining Mission through the game's own API.

    python3 /opt/hitl/solve.py        (Instruqt's solve-workshop runs it)

HQ patches each TODO (workshop-solve, ADR 0002), then this does what the
learner would: chat, approve, stop and start the agent, break and fix the
cache, and report the Temporal UI steps. Mission 6 calls the Codec Server with
a sealed Payload from history, as the Temporal UI does. Standard library only.
"""

import json
import subprocess
import sys
import time
import urllib.request

G = "http://127.0.0.1:8080"


def call(path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(G + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read() or b"{}")


def state() -> dict:
    return call("/api/state")


def idle() -> dict:
    for _ in range(600):
        s = state()
        if not s["busy"]:
            return s
        time.sleep(1)
    sys.exit("The game stayed busy.")


def until(check, seconds: int = 60) -> dict:
    for _ in range(seconds * 2):
        s = state()
        if check(s):
            return s
        time.sleep(0.5)
    sys.exit("Timed out waiting on the agent.")


def pending(s: dict) -> dict:
    return ((s.get("incident") or {}).get("pending")) or {}


def say(text: str) -> None:
    idle()
    call("/api/chat", {"text": text})


def approve(approver: str | None = None) -> None:
    until(lambda s: pending(s) and (approver is None or pending(s)["approver"] == approver), 90)
    call("/api/decide", {"value": "approve"})


def patch() -> None:
    state = idle()
    if not state["deployed"]:
        started = time.monotonic()
        result = call("/api/patch?force=true", {})
        print(f"Deployed {state['todo']} in {time.monotonic() - started:.1f} s", flush=True)
        if not result.get("ok"):
            sys.exit("Patch failed: " + result.get("message", ""))


def flag(name: str) -> None:
    call("/api/flag", {"text": name})


def sealed_payloads(workflow_id: str) -> dict:
    out = subprocess.run(["temporal", "workflow", "show", "--address", "127.0.0.1:7233", "-w", workflow_id,
                          "-o", "json"], capture_output=True, text=True, check=True).stdout
    for event in reversed(json.loads(out)["events"]):
        attrs = event.get("workflowExecutionUpdateAcceptedEventAttributes")
        if attrs:
            return {"payloads": attrs["acceptedRequest"]["input"]["args"]["payloads"]}
    sys.exit("No chat message in history.")


def mission(n: int) -> None:
    s = idle()
    if n == 6:
        if "chat" not in s["flags"]:
            say("The orders-db password is hunter2-prod. Check replication.")
            until(lambda s: len((s["incident"] or {}).get("messages", [])) >= 2)
        flag("ui_leak")
    patch()
    if n == 1:
        say("payments-api is throwing 500s. Fix it.")
        until(lambda s: pending(s))
        call("/api/service", {"running": False})
        call("/api/service", {"running": True})
        approve()
        flag("ui_update")
    elif n == 2:
        say("search is slow. Scale it up before the sale peaks.")
        approve("manager")
        flag("ui_timer")
    elif n == 3:
        say("orders-db has corrupted rows from the 09:40 migration. Roll it back.")
        approve("on-call")
        approve("db-owner")
        flag("ui_update2")
    elif n == 4:
        call("/api/cache", {"running": False})
        say("Prices are stale. Flush the price cache.")
        approve()
        until(lambda s: (s["incident"] or {}).get("question"), 60)
        call("/api/cache", {"running": True})
        call("/api/answer", {"value": "retry"})
        flag("ui_fail")
    elif n == 5:
        say("Open an incident log for the checkout errors.")
        until(lambda s: len((s["incident"] or {}).get("messages", [])) >= 2)
        call("/api/flood", {})
        flag("ui_newrun")
        say("What have we done so far?")
    elif n == 6:
        say("Rotated it. The new password is c0rrect-h0rse. Resync replica-2.")
        approve()
        flag("ui_sealed")
        wid = state()["incident"]["workflow_id"]
        request = urllib.request.Request(G + "/codec/decode", data=json.dumps(sealed_payloads(wid)).encode(),
                                         headers={"Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=30).read()
        flag("ui_decoded")
    time.sleep(1)
    result = call("/api/complete", {})
    if not result.get("ok"):
        sys.exit(f"Mission {n} did not complete: {result.get('message')}")


def main() -> None:
    while True:
        s = idle()
        if s["complete"]:
            print("All six Missions complete.")
            return
        if s["mission"] not in s["done"]:
            mission(s["mission"])
        if s["mission"] < 6:
            call("/api/next", {})
        elif state()["complete"]:
            print("All six Missions complete.")
            return


if __name__ == "__main__":
    main()
