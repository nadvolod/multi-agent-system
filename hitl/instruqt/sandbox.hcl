# One container: the Temporal dev server, the Temporal UI, the agent's Worker, the game,
# VS Code (code-server) and Caddy, which serves the game and VS Code on 8080.
resource "container" "workshop" {
  image {
    # The published Human in the Loop image, pinned by digest. setup-lab.sh adds this
    # branch's game and VS Code on top, so it needs no rebuild to try the new layout.
    name = "ghcr.io/nadvolod/hitl-python-sandbox@sha256:329c3613b475fdef937e57021af18cf479bf348e1589178845884b3f866e3c87"
  }

  # The image's CMD is a shell; keep the container running for the lab's scripts.
  entrypoint = ["/bin/sh", "-c"]
  command    = ["sleep infinity"]

  environment = {
    PYTHONUNBUFFERED            = "1"
    UV_FROZEN                   = "1"
    OPENAI_AGENTS_DISABLE_TRACING = "1"
  }

  resources {
    cpu    = 2000
    memory = 8192
  }

  port {
    local = 8080
  }
}
