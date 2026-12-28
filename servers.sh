#!/usr/bin/env bash
# The test servers of the second set of sites, in Docker Desktop. Git Bash, WSL or Linux.
#
#   ./servers.sh list              every site: address, running or stopped, account made or not
#   ./servers.sh up immich         start it; the first time also make the test account and API key
#   ./servers.sh info immich       the website address, the address for the app, the account
#   ./servers.sh logs immich       follow the server's log (Ctrl+C stops following, not the server)
#   ./servers.sh down immich       stop it; its data stays
#   ./servers.sh reset immich      stop it and delete its data, its account and its saved sign-ins
#
# Docker Desktop must be running. Servers listen on 127.0.0.1 only; the emulator reaches them at
# 10.0.2.2:<port>. The test account's password and API key go to .parity/servers.env, never to
# the screen. Then test the site with ./web.sh <site> and ./app.sh <site>.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ $# -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi

exec ./run.sh servers "$@"
