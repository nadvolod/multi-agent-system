#!/bin/bash
# ABOUTME: Runs when the learner's editor attaches to the codespace. Waits for Mission
# Control, prints its address as a link in the terminal, and asks the browser to open it.
# The port's own auto-open is not enough: the Lab starts before any editor is attached,
# so the editor never sees the port appear.
if [ -n "${CODESPACE_NAME:-}" ]; then
    URL="https://${CODESPACE_NAME}-8080.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}/"
else
    URL="http://localhost:8080/"
fi
echo "Starting the Lab..."
for _ in $(seq 1 180); do
    curl -sf -o /dev/null http://127.0.0.1:8080/api/state && break
    sleep 1
done
echo
echo "=================================================================="
echo "  Mission Control is ready. Open it here (Cmd/Ctrl + click):"
echo
echo "  $URL"
echo "=================================================================="
echo
# The editor's helper opens the address in a new browser tab. A popup blocker may stop it;
# the link above always works.
if [ -n "${BROWSER:-}" ]; then "$BROWSER" "$URL" >/dev/null 2>&1 || true; fi
