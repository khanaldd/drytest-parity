#!/usr/bin/env bash
# Prepare a macOS machine to run the Android half: JDK, Android SDK tools, one
# emulator, and the GitNex app.
#
# UNTESTED: this script was written on a machine without the Android tools and has
# never been run. Read it before running it, and expect to adjust a step or two.
# It needs about 8 GB of disk and at least 8 GB of RAM (16 GB is more comfortable).
#
# Usage:
#   scripts/setup_android.sh /path/to/GitNex.apk
#
# Get the APK from https://f-droid.org/packages/org.mian.gitnex/ ("Download APK").
# Note the version you download: it is recorded in every report.

set -euo pipefail

APK="${1:-}"
if [ -z "$APK" ] || [ ! -f "$APK" ]; then
  echo "usage: scripts/setup_android.sh /path/to/GitNex.apk" >&2
  exit 3
fi
if ! command -v brew >/dev/null; then
  echo "error: Homebrew is required (https://brew.sh)" >&2
  exit 3
fi

AVD_NAME="parity"
API_LEVEL="34"
case "$(uname -m)" in
  arm64) ABI="arm64-v8a" ;;
  x86_64) ABI="x86_64" ;;
  *) echo "error: unsupported CPU $(uname -m)" >&2; exit 3 ;;
esac
IMAGE="system-images;android-${API_LEVEL};google_apis;${ABI}"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
mkdir -p "$ANDROID_HOME"

echo "== 1/5 Java and the Android command-line tools =="
brew install --cask temurin android-commandlinetools

echo "== 2/5 SDK packages (accept the licences when asked) =="
sdkmanager --sdk_root="$ANDROID_HOME" "platform-tools" "emulator" "platforms;android-${API_LEVEL}" "$IMAGE"
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"

echo "== 3/5 Create the emulator '$AVD_NAME' =="
if ! avdmanager list avd | grep -q "Name: ${AVD_NAME}$"; then
  echo "no" | avdmanager create avd --name "$AVD_NAME" --package "$IMAGE" --device "pixel_6"
fi

echo "== 4/5 Start the emulator and wait for it to boot =="
if ! adb get-state >/dev/null 2>&1; then
  nohup emulator -avd "$AVD_NAME" -no-snapshot-load -no-boot-anim -netdelay none -netspeed full \
    >/tmp/parity-emulator.log 2>&1 &
fi
adb wait-for-device
until [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ]; do sleep 2; done

echo "== 5/5 Install GitNex =="
adb install -r "$APK"

cat <<EOF

Done. Add these two lines to your shell profile so 'adb' is found later:

  export ANDROID_HOME="$ANDROID_HOME"
  export PATH="\$ANDROID_HOME/platform-tools:\$ANDROID_HOME/emulator:\$PATH"

Next, from the project folder, with the emulator still running:

  ./run.sh doctor
  ./run.sh bootstrap                  # only if this machine has no server snapshot yet
  ./run.sh setup --platform web
  ./run.sh setup --platform android   # signs GitNex in and saves the emulator snapshot
  ./run.sh learn
  ./run.sh test --target android

First thing to check: GitNex must accept a plain http:// server (the test server
has no TLS). If the sign-in fails for that reason, see "Known risks" in README.md.
EOF
