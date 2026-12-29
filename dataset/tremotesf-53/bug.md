# Tremotesf #53: Alternative limits don't work properly

- Report:           https://github.com/equeim/tremotesf-android/issues/53 (opened 2021-03-05)
- The fix:          https://github.com/equeim/tremotesf-android/commit/0a3906bf4f3fdc68de085b29b3584eaa20609810, in 2.4.0
- APK before fix:   2.3.2, versionCode 4038 (the last version before the fix; the report names none)
- APK after fix:    2.4.0 (see apk-after.txt)
- Server version:   Transmission 3.00
- Server API check: POST /transmission/rpc session-get -> alt-speed-down, alt-speed-up
- Record from:      https://github.com/khanaldd/datasettest-parity, case tremotesf-53 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The value typed for the alternative download limit is stored for the download and the upload, and the value typed for the upload is never sent.

## Steps in the app
1. Allow or deny the notifications if Android asks.
2. Type a name, the address 10.0.2.2 and the port 17710, leave the authentication off, and save.
3. Open the settings of the Transmission server from the list of torrents, then Speed.
4. Tick the alternative speed limits.
5. Type 111 as the alternative download limit. This is where the bug acts: the upload limit becomes 111 too.
6. Type 222 as the alternative upload limit.
7. Go back; there is no Save button, every change is sent at once.

## Neutral goal (the task without the symptom)
Connect to the Transmission server {server}. It asks for no user name and no password. Where the report gives no values, use 111 kB/s as the alternative download limit and 222 kB/s as the alternative upload limit. Then turn the server's alternative speed limits on and set them to 111 kB/s for the download and 222 kB/s for the upload.

## Expected difference
Website stores: download 111, upload 222
App (before fix) stores: download 111, upload 111

## Needs
Nothing but the server. The report gives no values; both agents are told 111 and 222, so that the two limits differ from each other and from the start (50).
