#!/bin/bash
# ABOUTME: Check: the game counts this Mission complete (its Deploy passed and every step,
# Temporal UI ones included, was done) or HQ solved it for the learner.
set -uo pipefail
curl -sf http://127.0.0.1:8080/api/state | python3 -c '
import json, os, sys
s = json.load(sys.stdin)
sys.exit(0 if int(os.environ["MISSION"]) in s["done"] else 1)'
