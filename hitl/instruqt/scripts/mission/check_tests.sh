#!/bin/bash
# ABOUTME: Check: the Exercise passes the tests for this Mission and every earlier one
# (workshop-check, ADR 0002). Its message names the file and the TODO.
set -uo pipefail
exec workshop-check /root/workshop/human-in-the-loop/exercise "${MISSION}"
