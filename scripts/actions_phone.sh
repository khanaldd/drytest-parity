#!/usr/bin/env bash
# The phone of a GitHub Actions machine: the same virtual device as in the local tests (Android 37 with Google Play,
# 1080 x 2400 at 420 dpi, 2 GB), without a window. The tool starts it itself (PARITY_AVD).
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
echo no | "$manager/avdmanager" create avd --force --name "$PARITY_AVD" --package "$image" --device pixel_6 >/dev/null
config="${ANDROID_AVD_HOME:-$HOME/.android/avd}/$PARITY_AVD.avd/config.ini"
[ -f "$config" ] || config=$(find "$HOME" -path "*$PARITY_AVD.avd/config.ini" 2>/dev/null | head -1)
while IFS='=' read -r key value; do
  sed -i "/^$key *=/d" "$config"
  echo "$key=$value" >> "$config"
done <<'SET'
hw.lcd.width=1080
hw.lcd.height=2400
hw.lcd.density=420
hw.ramSize=2048
hw.cpu.ncore=4
hw.keyboard=yes
hw.initialOrientation=portrait
vm.heapSize=336
disk.dataPartition.size=10G
sdcard.size=512M
SET
"$ANDROID_HOME/emulator/emulator" -accel-check || true
"$ANDROID_HOME/emulator/emulator" -list-avds
missing=$(find "$ANDROID_HOME/emulator/qemu/linux-x86_64" -name "qemu-system-x86_64*" -exec ldd {} \; 2>/dev/null | grep "not found" | grep -v "lib64/" | sort -u | head -8 || true)
echo "::notice title=phone::$(grep Revision "$ANDROID_HOME/emulator/source.properties") ; libraries the program looks for elsewhere: ${missing//$'\n'/, }"
