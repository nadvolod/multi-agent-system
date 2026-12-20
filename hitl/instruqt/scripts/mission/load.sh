#!/bin/bash
# ABOUTME: A Mission page opened: load that Mission ($MISSION) into the game. Waits for the
# game, since a learner can be faster than a cold start.
set -uo pipefail
for i in $(seq 1 120); do
    OUT="$(curl -sf -X POST -H 'Content-Type: application/json' -d "{\"mission\": ${MISSION}}" \
        http://127.0.0.1:8080/api/mission)" && echo "$OUT" | grep -q '"ok": *true' && { echo "Mission ${MISSION} loaded"; exit 0; }
    sleep 1
done
echo "The game did not load Mission ${MISSION}. Last answer: ${OUT:-none}" >&2
exit 1
