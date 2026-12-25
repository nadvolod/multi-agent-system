#!/bin/bash
# ABOUTME: Lab start for Codespaces and any dev container. Does what Instruqt's
# hitl/instruqt/scripts/setup-lab.sh does, without Instruqt: puts this checkout's game,
# scripts and VS Code settings on the Sandbox Image, picks the model, then starts the
# Temporal dev server, VS Code, the game and Caddy on 8080.
set -uo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/hitl"

# --- this checkout's game and scripts (setup-lab.sh downloads them from GitHub instead) ---
# The game's Python package and tests; its venv and lockfile in the image stay as they are.
cp -r "$SRC/game/hitl/." /opt/hitl/hitl/
cp -r "$SRC/game/tests/." /opt/hitl/tests/
cp "$SRC/game/solve.py" "$SRC/game/scenarios.py" "$SRC/game/playthrough.py" /opt/hitl/ 2>/dev/null || true
install -m 0755 "$SRC"/sandbox/bin/* /usr/local/bin/
mkdir -p /usr/local/share/hitl
cp "$SRC/sandbox/Caddyfile" /usr/local/share/hitl/Caddyfile
cp "$SRC/sandbox/code-server/settings.json" /usr/local/share/hitl/code-server-settings.json
rm -rf /usr/local/share/hitl/hitl-coach && cp -r "$SRC/sandbox/code-server/hitl-coach" /usr/local/share/hitl/hitl-coach

# The Exercise and the Solution, once: the image may be older than this checkout. Only their
# own files; the venvs in the image stay. Never again after that, so a codespace that stops
# and starts keeps the learner's code.
WORKSHOP=/root/workshop/human-in-the-loop
if [ ! -f /root/.hitl/exercise-synced ]; then
    for part in exercise solution; do
        cp "$SRC/$part"/*.py "$SRC/$part/pyproject.toml" "$SRC/$part/TODOS.md" "$WORKSHOP/$part/"
        mkdir -p "$WORKSHOP/$part/tests" && cp "$SRC/$part"/tests/*.py "$WORKSHOP/$part/tests/"
    done
    mkdir -p /root/.hitl && touch /root/.hitl/exercise-synced
fi

install-lab-tools || { echo "==> Could not install VS Code and Caddy" >&2; exit 1; }

# --- the model ---------------------------------------------------------------------------
# No key broker here. A learner who sets OPENAI_API_KEY (a Codespaces secret, for one) gets
# a real model; everyone else gets the scripted model, which needs no key.
if [ -n "${OPENAI_API_KEY:-}" ]; then
    {
        echo "OPENAI_API_KEY=${OPENAI_API_KEY}"
        [ -n "${OPENAI_BASE_URL:-}" ] && echo "OPENAI_BASE_URL=${OPENAI_BASE_URL}"
        echo "AGENT_MODEL=${AGENT_MODEL:-gpt-4o}"
    } > /root/.litellm-env
    chmod 600 /root/.litellm-env
    echo "==> OPENAI_API_KEY is set; the game runs ${AGENT_MODEL:-gpt-4o}."
else
    echo "AGENT_MODEL=scripted" > /root/.litellm-env
    echo "==> No LLM key; the game runs the scripted model."
fi

# --- start everything --------------------------------------------------------------------
# In a session of their own: Codespaces runs this script in a terminal it closes when the
# script ends, and that hangup stops the Temporal dev server and VS Code (nohup is not
# enough for them).
# HITL_NAV=game: no Instruqt pages here, so the game shows its own Mission bar.
HITL_NAV=game setsid --wait bash -c '
    start-dev-server || true
    start-code || true
    start-hitl || exit 1
    start-proxy || exit 1
' < /dev/null || exit 1
echo "==> Mission Control is up on port 8080."
