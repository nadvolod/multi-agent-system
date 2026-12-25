# Sandbox Image for Human in the Loop (AI agent approvals as one game view, Python).
# Instruqt 2.0: also VS Code (code-server) and Caddy, so the game frames the editor.
# Build context is hitl/ so this can COPY exercise/, solution/ and game/.
#
#   docker buildx build --platform linux/amd64 --build-arg PROVE=0 \
#     -f sandbox/Dockerfile -t ghcr.io/nadvolod/hitl-python-sandbox:latest --push .
#
# linux/amd64 is required for Instruqt. To test locally on Apple Silicon, build
# natively (an emulated image is too slow for the dev server):
#   docker buildx build -f sandbox/Dockerfile -t hitl-python-sandbox:local --load .

FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
      curl ca-certificates procps \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.16 /uv /uvx /usr/local/bin/

# --- Temporal CLI and the Temporal Web UI ------------------------------------
# TARGETARCH has no default on purpose: a default overrides BuildKit's value and
# puts amd64 binaries in a local arm64 build.
ARG TARGETARCH
ARG TEMPORAL_CLI_VERSION=1.10.1
RUN curl -fsSL \
      "https://github.com/temporalio/cli/releases/download/v${TEMPORAL_CLI_VERSION}/temporal_cli_${TEMPORAL_CLI_VERSION}_linux_${TARGETARCH}.tar.gz" \
    | tar -xz -C /usr/local/bin temporal
# The Temporal Web UI the game frames under /ui. Coach marks find its buttons by
# their accessible names: rerun game/playthrough.py after bumping it.
ARG UI_SERVER_VERSION=2.58.1
RUN curl -fsSL \
      "https://github.com/temporalio/ui-server/releases/download/v${UI_SERVER_VERSION}/ui-server_${UI_SERVER_VERSION}_linux_${TARGETARCH}.tar.gz" \
    | tar -xz -C /usr/local/bin ui-server

# --- Lab helpers (ADR 0002 Check and Skip, process control) -------------------
COPY sandbox/bin/ /usr/local/bin/
RUN chmod +x /usr/local/bin/workshop-check /usr/local/bin/workshop-solve /usr/local/bin/start-dev-server \
      /usr/local/bin/stop-app /usr/local/bin/start-hitl /usr/local/bin/start-code /usr/local/bin/start-proxy \
      /usr/local/bin/install-lab-tools /usr/local/bin/install-hitl-coach /usr/local/bin/hitl-mission

# --- VS Code in the browser and Caddy (Instruqt 2.0 one-screen layout) ---------
# code-server edits the Exercise; Caddy serves it under /code next to the game on 8080.
COPY sandbox/Caddyfile /usr/local/share/hitl/Caddyfile
COPY sandbox/code-server/settings.json /usr/local/share/hitl/code-server-settings.json
COPY sandbox/code-server/hitl-coach/ /usr/local/share/hitl/hitl-coach/
RUN install-lab-tools

# --- The Workshop source and the game -----------------------------------------
ENV WORKSHOP=/root/workshop/human-in-the-loop
COPY exercise/ ${WORKSHOP}/exercise/
COPY solution/ ${WORKSHOP}/solution/
COPY game/ /opt/hitl/
RUN rm -rf ${WORKSHOP}/*/.venv /opt/hitl/.venv \
    && find ${WORKSHOP} /opt/hitl -name __pycache__ -o -name .pytest_cache | xargs rm -rf

# --- Pre-warm and prove -------------------------------------------------------
# PROVE=0 skips the Solution's tests (use it only for an emulated amd64 build;
# prove the same commit natively first). Either way the dev server that
# WorkflowEnvironment uses is downloaded now, so a Deploy's Check takes seconds.
ARG PROVE=1
WORKDIR ${WORKSHOP}/solution
RUN uv sync --frozen \
    && if [ "$PROVE" = "1" ]; then uv run --frozen pytest -q; \
       else uv run --frozen python -c "exec('import asyncio\nfrom temporalio.testing import WorkflowEnvironment as E\nasync def m():\n    e = await E.start_local()\n    await e.shutdown()\nasyncio.run(m())')"; fi

WORKDIR ${WORKSHOP}/exercise
RUN uv sync --frozen \
    && uv run --frozen python -c "import activities, agent, codec, durable, llm, model, production, service, shared, worker, workflow"

WORKDIR /opt/hitl
RUN uv sync --frozen \
    && if [ "$PROVE" = "1" ]; then uv run --frozen pytest -q; fi \
    && find ${WORKSHOP} /opt/hitl -name __pycache__ -o -name .pytest_cache | xargs rm -rf

ENV PYTHONUNBUFFERED=1 UV_FROZEN=1 TEMPORAL_API_KEY= OPENAI_AGENTS_DISABLE_TRACING=1
WORKDIR /root
CMD ["/bin/bash"]
