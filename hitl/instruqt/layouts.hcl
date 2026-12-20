# Mission pages: the game on top, the Mission's instructions and Check in a short row below.
resource "layout" "mission" {
  column {
    row {
      height = "84"

      tab "mission_control" {
        target    = resource.service.mission_control
        title     = "Mission Control"
        active    = true
        closeable = false
        movable   = false
      }
    }

    row {
      height = "16"

      instructions {
        title     = "Mission"
        closeable = false
        movable   = false
      }
    }
  }
}

# The welcome page has more to read, so its row is taller.
resource "layout" "welcome" {
  column {
    row {
      height = "60"

      tab "mission_control" {
        target    = resource.service.mission_control
        title     = "Mission Control"
        active    = true
        closeable = false
        movable   = false
      }
    }

    row {
      height = "40"

      instructions {
        title     = "Welcome"
        closeable = false
        movable   = false
      }
    }
  }
}
