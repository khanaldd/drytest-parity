#!/usr/bin/env bash
# Test one dataset bug end to end. Git Bash or WSL.
#
#   ./bug.sh pinboard-335                  the whole check, with the website run twice
#   ./bug.sh pinboard-335 --confirm 1      the website once (faster)
#
# What it does:
#   1. resets the bug's server, then starts it at the version the report names (Docker, ./servers.sh up <site>)
#   2. ./web.sh <site>: the task on the website, which becomes the reference (the bug report is NOT given)
#   3. ./app.sh <site> --apk before: the app version that has the bug
#   4. ./app.sh <site> --apk after:  the app version with the fix
#   5. judges by what each app run really ended as (its verdict), not by exit codes:
#        DETECTED      the buggy app stored different data than the website and the fixed app matched it
#        MISSED        the buggy app finished and stored the same data as the website: the bug did not show
#        INCONCLUSIVE  an app run did not finish the task (sign-in failed, the agent gave up, the app crashed)
#
# The bug's record is dataset/<package id>/bug.md; <site> is the folder name under config/.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ $# -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi
SITE="$1"; shift
CONFIRM=(--confirm 2)
if [ "${1:-}" = "--confirm" ] && [ -n "${2:-}" ]; then CONFIRM=(--confirm "$2"); shift 2; fi

OUT="results/bugs"; mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M%S)
LOG="$OUT/$SITE-$STAMP.txt"
say() { echo "$@" | tee -a "$LOG"; }
# the verdict kinds an app run ended with, e.g. "STATE_MISMATCH" or "TARGET_INCOMPLETE" (from its own log)
# (a sign-in's own "SETUP OK" / "SETUP FAILED" line is not a journey verdict and is left out)
kinds() { grep -oE "\] [a-z0-9-]+  RESULT  [A-Z_]+" "$1" | awk '{print $NF}' | grep -v "^SETUP$" | sort -u | tr '\n' ' '; }

say "######## bug $SITE ########"
# One Muse side chat for this whole bug: the website run and both app runs continue in the same chat.
export PARITY_MUSE_CHAT_FILE="$PWD/$OUT/$SITE-$STAMP.chat"
if [ -f "docker/$SITE/compose.yml" ]; then
  # Every bug starts from a clean server: leftovers of an earlier or interrupted run (a second bookmark with the
  # same title, a changed reading position) would change what the agents see and what is compared.
  say "resetting the server of $SITE to a clean state"
  ./servers.sh reset "$SITE" > /dev/null 2>&1 || true
  ./servers.sh up "$SITE" 2>&1 | tee -a "$LOG"
  if [ "${PIPESTATUS[0]}" -ne 0 ]; then say "RESULT $SITE: the server did not start (see above)"; exit 3; fi
fi
./web.sh "$SITE" "${CONFIRM[@]}" 2>&1 | tee -a "$LOG"; web=${PIPESTATUS[0]}
if [ "$web" -ne 0 ]; then say "RESULT $SITE: INCONCLUSIVE, the website run did not give a reference (exit $web)"; exit 2; fi
BEFORE_LOG="$OUT/$SITE-$STAMP.before.tmp"; AFTER_LOG="$OUT/$SITE-$STAMP.after.tmp"
./app.sh "$SITE" --apk before 2>&1 | tee -a "$LOG" > "$BEFORE_LOG"; before=${PIPESTATUS[0]}
./app.sh "$SITE" --apk after 2>&1 | tee -a "$LOG" > "$AFTER_LOG"; after=${PIPESTATUS[0]}
kb=$(kinds "$BEFORE_LOG"); ka=$(kinds "$AFTER_LOG"); rm -f "$BEFORE_LOG" "$AFTER_LOG"
has() { case " $1" in *" $2 "*) return 0 ;; *) return 1 ;; esac; }

echo; say "================ BUG $SITE ================"
say "app before the fix ended as: ${kb:-nothing (exit $before)}"
say "app after the fix ended as:  ${ka:-nothing (exit $after)}"
if has "$kb" STATE_MISMATCH && has "$ka" PARITY_OK; then
  say "RESULT $SITE: DETECTED. The buggy app stored different data than the website, and the fixed app matched it."
elif has "$kb" STATE_MISMATCH && has "$ka" STATE_MISMATCH; then
  say "RESULT $SITE: DIFFERENCE BEFORE AND AFTER. Both app versions differ from the website: check by hand."
elif has "$kb" STATE_MISMATCH; then
  say "RESULT $SITE: DETECTED-UNCONFIRMED. The buggy app differs; the fixed app did not finish, so the fix is unconfirmed."
elif has "$kb" PARITY_OK; then
  say "RESULT $SITE: MISSED. The buggy app finished and stored the same data as the website, so the bug did not show."
else
  say "RESULT $SITE: INCONCLUSIVE. The buggy app did not finish the task (${kb:-no verdict})."
fi
say "Details: results/$SITE/runs/ (the last three runs) and $LOG"
