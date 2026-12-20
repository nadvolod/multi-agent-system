# One task per Mission page. Its first condition's setup loads the Mission into the game
# when the page opens; its solve is the page's Solve for me (HQ patches and deploys the
# TODO, and the game counts the Mission done). Every check reads the game's own state, or
# runs the Workshop's gated tests (ADR 0002), so a Check proves what happened.

resource "task" "approve_it" {
  description = "Make the agent wait for your approval, even while its Worker is down."

  config {
    target            = resource.container.workshop
    timeout           = "200s"
    working_directory = "/root"
    environment       = { MISSION = "1" }
  }

  condition "tests" {
    description = "TODO 1 waits for the decide Update, with timeout=APPROVAL_TIMEOUT"
    config {
      target  = resource.container.workshop
      timeout = "200s"
      environment = { MISSION = "1" }
    }
    setup {
      script = "scripts/mission/load.sh"
    }
    check {
      script          = "scripts/mission/check_tests.sh"
      failure_message = "TODO 1 doesn't pass its tests yet. Press Deploy in Mission Control to see why."
    }
    solve {
      script = "scripts/mission/solve.sh"
    }
  }

  condition "restarted" {
    description = "The agent kept waiting while its Worker was stopped"
    config {
      target  = resource.container.workshop
      timeout = "200s"
      environment = { MISSION = "1", FLAG = "restarted" }
    }
    check {
      script          = "scripts/mission/check_flag.sh"
      failure_message = "While the approval waits, Stop the Worker in Production, then Start it again."
    }
  }

  condition "complete" {
    description = "You approved the restart, and payments-api is back up"
    config {
      target  = resource.container.workshop
      timeout = "200s"
      environment = { MISSION = "1" }
    }
    check {
      script          = "scripts/mission/check_done.sh"
      failure_message = "Approve the card in Approvals, then follow the coach to the end of the Mission."
    }
  }
}

resource "task" "nobody_answered" {
  description = "Escalate to the manager when on-call doesn't answer in time."

  config {
    target            = resource.container.workshop
    timeout           = "200s"
    working_directory = "/root"
    environment       = { MISSION = "2" }
  }

  condition "tests" {
    description = "TODO 2 gives each approver 20 seconds"
    config {
      target  = resource.container.workshop
      timeout = "200s"
      environment = { MISSION = "2" }
    }
    setup {
      script = "scripts/mission/load.sh"
    }
    check {
      script          = "scripts/mission/check_tests.sh"
      failure_message = "TODO 2 doesn't pass its tests yet. Press Deploy in Mission Control to see why."
    }
    solve {
      script = "scripts/mission/solve.sh"
    }
  }

  condition "escalated" {
    description = "On-call's timer ran out, and you approved as the manager"
    config {
      target  = resource.container.workshop
      timeout = "200s"
      environment = { MISSION = "2", FLAG = "escalated" }
    }
    check {
      script          = "scripts/mission/check_flag.sh"
      failure_message = "Send the request and let on-call's 20 seconds run out, then approve as the manager."
    }
  }

  condition "complete" {
    description = "You approved as the manager and opened the timeout in the Temporal UI"
    config {
      target  = resource.container.workshop
      timeout = "200s"
      environment = { MISSION = "2" }
    }
    check {
      script          = "scripts/mission/check_done.sh"
      failure_message = "Approve as the manager, then follow the coach to the end of the Mission."
    }
  }
}
