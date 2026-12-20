# The whole top of the screen: the game, with VS Code and the Temporal UI inside it.
resource "service" "mission_control" {
  target = resource.container.workshop
  port   = 8080
  path   = "/"
}
