#!/bin/bash
# ABOUTME: Check: the game saw this Mission's step happen ($FLAG), e.g. the Worker restarted
# while an approval waited. Reads the game's own state, not what the page says.
set -uo pipefail
curl -sf http://127.0.0.1:8080/api/state | python3 -c '
import json, os, sys
s = json.load(sys.stdin)
m, flag = int(os.environ["MISSION"]), os.environ["FLAG"]
ok = s["mission"] == m and (flag in s["flags"] or m in s["done"])
sys.exit(0 if ok else 1)'
