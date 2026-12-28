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
    echo "::error title=$name::$(tail -n 12 "$out/$name.txt" | cut -c1-300 | sed 's/%/%25/g' | awk '{printf "%s%%0A", $0}')"
    docker ps -a > "$out/docker.txt" 2>&1
    exit 1
  fi
}
opens() {  # the app is installed anew, opened, and its first screen is read as the agent reads it
  local package activity
  package=$(.venv/bin/python -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["android"]["package"])' "config/$bug/service.toml")
  bash run.sh --config "config/$bug" device || return 1
  activity=$(adb shell cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "$package" | tail -1 | tr -d '\r')
  adb shell am start -W -n "'$activity'" || return 1
  sleep 15
  adb exec-out screencap -p > "$out/first-screen.png"
  adb shell uiautomator dump /sdcard/first.xml >/dev/null && adb shell cat /sdcard/first.xml > "$out/first-screen.xml"
  adb shell pidof "$package" || { echo "$package does not run after its start"; return 1; }
  grep -o 'text="[^"]\{1,60\}"' "$out/first-screen.xml" | head -12
}
if [ -f "docker/$bug/compose.yml" ]; then stage server bash servers.sh up "$bug"; fi
stage probes bash run.sh check-site "$bug"
stage app opens; echo "::notice title=screen::$(tail -n 13 "$out/app.txt" | cut -c1-120 | awk "{printf \"%s%%0A\", \$0}")"
df -h / | tail -1
