#!/usr/bin/env bash
# Step 1 of 2: test a WEBSITE. Runs in Git Bash on Windows and in WSL or Linux.
#
#   ./web.sh gitea                   the private Gitea test server the tool builds itself
#                                    (also by address: ./web.sh http://127.0.0.1:3000)
#   ./web.sh gitea --journey create-issue      only one journey (repeat --journey for more)
#   ./web.sh gitea --policy scripted           fixed steps instead of the LLM (where scripts.toml exists)
#   ./run.sh sites                   every website that can be tested
#
# What it does, in order, and what you see:
#   1. checks the website's server (a real site: that the API token in .env works)
#   2. signs in, only if the saved sign-in no longer works. On a real website YOU sign in,
#      in the browser window that opens, then press Enter in this window
#   3. runs every journey (create a repository, an issue, ...) in a visible Chromium window;
#      each element is outlined in pink before the LLM's step uses it
#   4. saves each finished journey as memory for the app test, and says where everything is:
#        results/<site>/memory/<journey>.txt    what the app's agent will read
#        results/<site>/memory/<journey>.json   the whole website run
#        results/<site>/runs/runN/              log.txt, plan.txt, screenshots, LLM prompts and replies
#
# Then run ./app.sh <site> to test the Android app against this memory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ $# -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'
  echo
  ./run.sh sites || true
  exit 2
fi

exec ./run.sh web "$@"
