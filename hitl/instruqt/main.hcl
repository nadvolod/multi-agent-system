# Human in the Loop on Instruqt 2.0: a preview of the multi-agent workshop's one-screen lab.
# The game (Mission Control) fills the top of the screen and frames VS Code and the
# Temporal UI; each Mission is its own page in the row underneath, with its own Check.

resource "lab" "main" {
  title       = "Human in the Loop AI Agents (Python) · Instruqt 2.0 preview"
  description = "An AI ops agent wants to fix production. Make it ask you first, then escalate when nobody answers. Missions 1 and 2 of the Human in the Loop game, one Instruqt page each."
  layout      = resource.layout.mission

  settings {
    theme            = "modern-dark"
    skipping_enabled = true

    timelimit {
      duration = "1h"
      extend   = "15m"
    }

    idle {
      enabled = true
      timeout = "20m"
    }
  }

  content {
    chapter "human_in_the_loop" {
      title = "Human in the loop"

      page "welcome" {
        layout    = resource.layout.welcome
        reference = resource.page.welcome
      }

      page "mission_1" {
        reference = resource.page.mission_1
      }

      page "mission_2" {
        reference = resource.page.mission_2
      }
    }
  }

  # Overlays this branch's game and scripts on the published Sandbox Image, installs VS Code
  # and Caddy if the image lacks them, mints the LLM key, then starts everything.
  setup {
    script  = "scripts/setup-lab.sh"
    target  = resource.container.workshop
    timeout = "15m"
    environment = {
      SOURCE_REPO   = "nadvolod/multi-agent-system"
      SOURCE_BRANCH = "instruqt-v2-hitl"
      # With the team secret below configured, the agent uses a real LLM. Without it, the
      # game runs its scripted model, which is enough to try the layout.
      # TEMPORAL_LITELLM_BROKER_SECRET = resource.secret.litellm_broker.value
    }
  }
}

# Uncomment once TEMPORAL_LITELLM_BROKER_SECRET exists in the 2.0 team's secrets: a declared
# secret that doesn't exist stops every session from starting.
# resource "secret" "litellm_broker" {
#   reference = "TEMPORAL_LITELLM_BROKER_SECRET"
# }
