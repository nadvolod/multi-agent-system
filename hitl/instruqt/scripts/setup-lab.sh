#!/bin/bash
# ABOUTME: Lab setup (Instruqt 2.0). Puts this branch's game, scripts and VS Code settings
# on the published Sandbox Image, installs VS Code and Caddy if the image lacks them, mints
# the learner's LLM key, then starts the dev server, VS Code, the game and Caddy.
set -uo pipefail
REPO="${SOURCE_REPO:-nadvolod/multi-agent-system}"
BRANCH="${SOURCE_BRANCH:-main}"

# --- this branch's game and scripts --------------------------------------------------
echo "==> Fetching ${REPO}@${BRANCH}"
rm -rf /tmp/src && mkdir -p /tmp/src
curl -fsSL --retry 5 "https://codeload.github.com/${REPO}/tar.gz/refs/heads/${BRANCH}" \
    | tar -xz -C /tmp/src --strip-components=1 || { echo "==> Could not fetch ${REPO}@${BRANCH}" >&2; exit 1; }
SRC=/tmp/src/hitl
# The game's Python package and tests; its venv and lockfile in the image stay as they are.
cp -r "$SRC/game/hitl/." /opt/hitl/hitl/
cp -r "$SRC/game/tests/." /opt/hitl/tests/
cp "$SRC/game/solve.py" "$SRC/game/scenarios.py" "$SRC/game/playthrough.py" /opt/hitl/ 2>/dev/null || true
install -m 0755 "$SRC"/sandbox/bin/* /usr/local/bin/
mkdir -p /usr/local/share/hitl
cp "$SRC/sandbox/Caddyfile" /usr/local/share/hitl/Caddyfile
cp "$SRC/sandbox/code-server/settings.json" /usr/local/share/hitl/code-server-settings.json
rm -rf /usr/local/share/hitl/hitl-coach && cp -r "$SRC/sandbox/code-server/hitl-coach" /usr/local/share/hitl/hitl-coach

install-lab-tools || { echo "==> Could not install VS Code and Caddy" >&2; exit 1; }

# --- the LLM key (the same broker as the classic Track) ------------------------------
# A per-learner LiteLLM key with a budget. If it fails, the game runs the scripted model.
export INSTRUQT_BROKER_URL="${INSTRUQT_BROKER_URL:-https://litellm-broker-instruqt.tmprl-demo.cloud}"
export INSTRUQT_BROKER_KEY_ID="${INSTRUQT_BROKER_KEY_ID:-v1}"
export INSTRUQT_LITELLM_TRACK_ID="${INSTRUQT_LITELLM_TRACK_ID:-temporal-human-in-the-loop-python}"
BROKER="${SECRET_BROKER_BASE_URL:-https://tmprl-dem-cld-secret-broker-429214323166-us-west-1.s3.us-west-1.amazonaws.com/secret-broker}"
if [ -n "${TEMPORAL_LITELLM_BROKER_SECRET:-}" ] \
    && curl -fsSL --retry 5 --retry-all-errors "$BROKER/${SECRET_BROKER_VERSION:-main}/install.sh" -o /tmp/install-secret-broker.sh \
    && SECRET_BROKER_BASE_URL="$BROKER" SECRET_BROKER_VERSION="${SECRET_BROKER_VERSION:-main}" sh /tmp/install-secret-broker.sh \
    && secret-broker litellm --duration=1d --budget=5; then
    MODEL="$(. /root/.litellm-env >/dev/null 2>&1; echo "${OPENAI_MODEL:-gpt-4o}")"
    if (set -a; . /root/.litellm-env; set +a; AGENT_MODEL="$MODEL" python3 - <<'PY'
import json, os, urllib.request
base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
body = {"model": os.environ["AGENT_MODEL"], "messages": [{"role": "user", "content": "Say ok."}], "max_tokens": 5}
req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(),
    headers={"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})
urllib.request.urlopen(req, timeout=30).read()
PY
    ); then
        echo "==> LLM check passed: ${MODEL}"
        echo "AGENT_MODEL=${MODEL}" >> /root/.litellm-env
    else
        echo "==> LLM check failed for ${MODEL}; the game runs the scripted model." >&2
        echo "AGENT_MODEL=scripted" >> /root/.litellm-env
    fi
else
    echo "==> No LLM key; the game runs the scripted model." >&2
    echo "AGENT_MODEL=scripted" > /root/.litellm-env
fi

# --- start everything ----------------------------------------------------------------
start-dev-server || true
start-code || true
start-hitl || exit 1
start-proxy || exit 1
echo "==> Lab setup complete."
