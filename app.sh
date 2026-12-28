#!/usr/bin/env bash
# Step 2 of 2: test the ANDROID APP of a website that ./web.sh has already tested.
# Runs in Git Bash on Windows and in WSL or Linux.
#
#   ./app.sh gitea                   test the GitNex app against the Gitea website memory
#   ./app.sh gitea --journey create-issue       only one journey
#   ./app.sh gitea --memory none               give the app's agent no memory (for comparison)
#
# What it does, in order, and what you see:
#   1. reads the memory of the website test (results/<site>/memory); stops if there is none
#   2. starts the emulator if it is not running, and finds the app on it. If the app is not
#      installed, its Play Store page opens on the emulator: tap Install there, and the test
#      continues by itself once the app is installed
#   3. signs in, only if the app is not signed in. For a real website YOU sign in, on the
#      emulator, then press Enter in this window
#   4. runs every journey in the app (watch the emulator window; a dot shows each tap) and
#      compares what the app stored on the server with what the website stored:
#        PARITY_OK          the app stored the same data as the website
#        STATE_MISMATCH     the app finished but stored different data: a CANDIDATE BUG
#        TARGET_INCOMPLETE  the journey could not be finished in the app: a CANDIDATE BUG
#   5. says where everything is: results/<site>/runs/runN/ (log.txt, test-android/report.md,
#      and per journey: screenshots, LLM prompts and replies, memory-given.txt, verdict.json)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ $# -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
  echo
  ./run.sh sites || true
  exit 2
fi

exec ./run.sh app "$@"
