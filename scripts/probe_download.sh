#!/usr/bin/env bash
# Does Android's own download program reach the test's server on this phone, and what lets it?
mkdir -p results/proof; exec > >(tee results/proof/said.txt) 2>&1
.venv/bin/python - <<'P' &
import http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length","5"); self.end_headers(); self.wfile.write(b"hello"); print("SERVED", self.path, flush=True)
    def do_HEAD(self):
        self.send_response(200); self.send_header("Content-Length","5"); self.end_headers()
http.server.ThreadingHTTPServer(("0.0.0.0",8123),H).serve_forever()
P
grep -n "def " src/parity/drivers/android_device.py | head -40
"$ANDROID_HOME/emulator/emulator" -avd "$PARITY_AVD" $PARITY_EMULATOR_ARGS -no-snapshot >/tmp/emu.log 2>&1 &
adb wait-for-device; until [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1 ]; do sleep 3; done; sleep 20
D=com.android.providers.downloads
adb shell dumpsys package $D | grep -iE "userId|targetSdk|sharedUser|LOCAL_NETWORK|NEARBY" | sort | uniq; adb shell dumpsys package $D | grep -A3 LOCAL_NETWORK
try() { echo "=== $1"; adb logcat -c; adb shell "content insert --uri content://downloads/my_downloads --bind uri:s:http\\://10.0.2.2\\:8123/$1 --bind is_public_api:b:true --bind destination:i:4 --bind hint:s:file\\:///sdcard/Download/$1.bin --bind visibility:i:2 --bind allowed_network_types:i:-1 --bind allow_metered:b:true --bind allow_roaming:b:true --bind notificationpackage:s:com.android.shell" 2>&1 | tail -3; sleep 32; adb logcat -d | grep -E "W DownloadManager|E DownloadManager|10.0.2.2" | head -8; adb shell "content query --uri content://downloads/my_downloads --projection _id:status:errorMsg" | tail -2; }
try plain
echo "--- pm grant"; adb shell pm grant $D android.permission.ACCESS_LOCAL_NETWORK; adb shell dumpsys package $D | grep LOCAL_NETWORK; try granted; exit 0
echo "--- appops"; adb shell appops set $D ACCESS_LOCAL_NETWORK allow; adb shell appops set --uid $D ACCESS_LOCAL_NETWORK allow; try appops
echo "--- compat"; adb shell am compat disable RESTRICT_LOCAL_NETWORK $D; adb shell dumpsys platform_compat | grep -iE "LOCAL_NETWORK|365139289" | head; try compat
echo "--- settings"; adb shell device_config list tethering | head -20; adb shell device_config list connectivity | head -20
