#!/bin/bash
# ABOUTME: Solve for me: HQ patches and deploys this Mission's TODO from the Solution, and
# the game counts the Mission done. The learner's other TODOs stay as they wrote them.
set -euo pipefail
# Make sure the game is on this page's Mission first (a no-op when it already is).
curl -sf -X POST -H 'Content-Type: application/json' -d "{\"mission\": ${MISSION}}" \
    http://127.0.0.1:8080/api/mission >/dev/null || true
curl -sf -X POST http://127.0.0.1:8080/api/solve --max-time 300 | python3 -c '
import json, sys
r = json.load(sys.stdin)
print(r)
sys.exit(0 if r.get("ok") else 1)'
