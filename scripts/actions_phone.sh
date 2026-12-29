#!/usr/bin/env bash
# The phone of a GitHub Actions machine: the same virtual device as in the local tests (Android 37 with Google Play,
# 1080 x 2400 at 420 dpi, 2 GB), without a window. The tool starts it itself (PARITY_AVD).
# The machine has 4 processors and no graphics card, so the phone gets 4 and draws at most 20 pictures a second: at 60 an app
# that draws all the time (Grocy's purchase form) had no time left to answer, and one step took 25 s.
set -Eeuo pipefail
log=/tmp/phone.log
exec > >(tee "$log") 2>&1
trap 'code=$?; sleep 1; echo "::error title=phone::line $LINENO, exit $code: $(tail -n 8 "$log" | cut -c1-250 | awk "{printf \"%s%%0A\", \$0}")"' ERR
image="system-images;android-37.0;google_apis_playstore;x86_64"
manager="$ANDROID_HOME/cmdline-tools/latest/bin"
yes 2>/dev/null | "$manager/sdkmanager" --licenses >/dev/null || true
for try in 1 2 3; do
  "$manager/sdkmanager" --install "platform-tools" "emulator" "$image" >/tmp/sdk.log 2>&1 && break
  tail -5 /tmp/sdk.log
  [ "$try" = 3 ] && { echo "::error::the phone's system image could not be installed: $(tail -1 /tmp/sdk.log)"; exit 1; }
  sleep $((try * 15))
done
echo no | "$manager/avdmanager" create avd --force --name "$PARITY_AVD" --package "$image" --device medium_phone >/dev/null
# Older avdmanager versions can write android-0 for the 37.0 image.
avd_ini="$ANDROID_AVD_HOME/$PARITY_AVD.ini"
target="$(grep '^target=' "$avd_ini" || true)"
echo "AVD target before correction: $target"
if [ "$target" = "target=android-0" ]; then sed -i 's/^target=android-0$/target=android-37.0/' "$avd_ini"; fi
grep -Fqx 'target=android-37.0' "$avd_ini" || { echo "::error::Unexpected AVD target: $target"; exit 1; }
config="$ANDROID_AVD_HOME/$PARITY_AVD.avd/config.ini"
while IFS='=' read -r key value; do
  sed -i "/^$key *=/d" "$config"
  echo "$key=$value" >> "$config"
done <<'SET'
hw.lcd.width=1080
hw.lcd.height=2400
hw.lcd.density=420
hw.ramSize=2048
hw.cpu.ncore=4
hw.lcd.vsync=20
hw.keyboard=yes
hw.initialOrientation=portrait
vm.heapSize=336
disk.dataPartition.size=10G
sdcard.size=512M
SET
"$ANDROID_HOME/emulator/emulator" -accel-check || true
"$ANDROID_HOME/emulator/emulator" -list-avds | grep -x "$PARITY_AVD"
echo "::notice title=phone::emulator $(grep Revision "$ANDROID_HOME/emulator/source.properties"), $(grep -h Revision "$ANDROID_HOME/system-images/android-37.0/google_apis_playstore/x86_64/source.properties") of the system image"
