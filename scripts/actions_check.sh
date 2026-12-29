#!/usr/bin/env bash
# Everything a bug's test needs except the language model: the server with its data, the probes, the phone, the app.
# What fails is written as a note of the job, so that it can be read without opening the log.
set -uo pipefail
bug="$1"
out="results/check/$bug"
mkdir -p "$out"
stage() {  # name, command ...
  local name="$1" begun=$SECONDS; shift
  echo "::group::$name"
  if "$@" > >(tee "$out/$name.txt") 2>&1; then
    echo "::endgroup::"; echo "::notice title=$name::done in $((SECONDS - begun)) s"
  else
    echo "::endgroup::"
    echo "::error title=$name::$(tail -n 22 "$out/$name.txt" | cut -c1-300 | sed 's/%/%25/g' | awk '{printf "%s%%0A", $0}')"
    docker ps -a > "$out/docker.txt" 2>&1
    exit 1
  fi
}
adb() { timeout 90 "$(type -P adb)" "$@"; }  # no command to the phone may wait for ever
quiet() {  # waits until the phone has settled after its first start: less than two of its processors busy, twice in a row
  local calm=0 try load
  for try in $(seq 1 36); do
    load=$(adb shell cat /proc/loadavg | cut -d' ' -f1)
    if awk "BEGIN{exit !($load < 2.5)}"; then calm=$((calm + 1)); else calm=0; fi
    [ "$calm" -ge 2 ] && break
    sleep 5
  done
  echo "phone's load $load after $((try * 5)) s"
}
why() {  # what the phone itself wrote about a system that went away
  sleep 5
  echo "system_server before $1, now $(adb shell pidof system_server)"
  adb shell cat /proc/meminfo | head -3
  adb logcat -d -b all > "$out/logcat.txt" 2>&1
  grep -E "FATAL|WATCHDOG|Watchdog|lowmemorykiller: Kill|Fatal signal|Abort message|system_server|died" "$out/logcat.txt" | cut -c1-230 | tail -14
}
opens() {  # the app is installed anew, opened, and its first screen is read as the agent reads it
  local package activity
  package=$(.venv/bin/python -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["android"]["package"])' "config/$bug/service.toml")
  bash run.sh --config "config/$bug" device || return 1
  quiet
  activity=$(adb shell cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "$package" | tail -1 | tr -d '\r')
  local before; before=$(adb shell pidof system_server)
  # `am start -W` never ends when the app goes on to another screen at once (2026-12-28: Etar, DAVx5, Nextcloud, ownCloud), and
  # some apps name a start screen that cannot be opened by name (K-9): what counts is that the app runs, below.
  timeout 40 "$(type -P adb)" shell am start -W -n "'$activity'"
  if [ $? != 124 ] && ! adb shell pidof "$package" >/dev/null; then
    adb shell am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p "$package"
  fi
  sleep 15
  adb exec-out screencap -p > "$out/first-screen.png"
  adb shell uiautomator dump /sdcard/first.xml >/dev/null && adb shell cat /sdcard/first.xml > "$out/first-screen.xml"
  adb shell pidof "$package" || { echo "$package does not run after its start"; why "$before"; return 1; }
  grep -oE '(text|content-desc)="[^"]{1,60}"' "$out/first-screen.xml" | head -12 || true  # some apps give no readable text
  return 0
}
if [ -f "docker/$bug/compose.yml" ]; then stage server bash servers.sh up "$bug"; fi
stage probes bash run.sh check-site "$bug"
stage app opens; echo "::notice title=screen::$(tail -n 13 "$out/app.txt" | cut -c1-120 | awk "{printf \"%s%%0A\", \$0}")"
df -h / | tail -1
