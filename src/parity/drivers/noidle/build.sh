#!/usr/bin/env bash
# Builds noidle.dex from NoIdleDump.java and ParityAgent.java (needs a JDK and the Android SDK's android.jar and d8).
#   JAVA_HOME="C:\Program Files\Android\Android Studio\jbr" bash src/parity/drivers/noidle/build.sh
# The .dex is kept in git next to its source, so running the tool needs neither a JDK nor d8.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-${LOCALAPPDATA:-$HOME}/Android/Sdk}}"
platform="$(ls -d "$sdk"/platforms/android-* | sort -V | tail -1)"
tools="$(ls -d "$sdk"/build-tools/* | sort -V | tail -1)"
javac="${JAVA_HOME:+$JAVA_HOME/bin/}javac"
d8="$tools/d8"; [ -f "$d8.bat" ] && d8="$d8.bat"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
"$javac" --release 8 -nowarn -cp "$platform/android.jar" -d "$work" "$here/NoIdleDump.java" "$here/ParityAgent.java" 2>&1 | grep -v "^warning" || true
[ -f "$work/NoIdleDump.class" ] || { echo "javac failed" >&2; exit 1; }
"$d8" --min-api 26 --lib "$platform/android.jar" --output "$work" "$work"/*.class
cp "$work/classes.dex" "$here/noidle.dex"
echo "built $here/noidle.dex ($(wc -c < "$here/noidle.dex") bytes) with $(basename "$platform") and build-tools $(basename "$tools")"
