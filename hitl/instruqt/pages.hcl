resource "page" "welcome" {
  title = "Welcome"
  file  = "instructions/welcome.md"
}

resource "page" "mission_1" {
  title = "Mission 1 · Approve it"
  file  = "instructions/mission_1.md"
  activities = {
    approve_it = resource.task.approve_it
  }
}

resource "page" "mission_2" {
  title = "Mission 2 · Nobody answered"
  file  = "instructions/mission_2.md"
  activities = {
    nobody_answered = resource.task.nobody_answered
  }
}
