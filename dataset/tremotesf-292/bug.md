# Tremotesf #292: Alternate Up/Down Speeds Reversed

- Report:           https://github.com/equeim/tremotesf-android/issues/292 (opened 2024-05-04)
- The fix:          https://github.com/equeim/tremotesf-android/commit/172c1c1179dc2c544d3b184620ae6c29cdebb0b7, in 2.11.0
- APK before fix:   2.10.2, versionCode 4057 (the last version before the fix; the report names none)
- APK after fix:    2.11.0 (see apk-after.txt)
- Server version:   Transmission 4.0.5
- Server API check: POST /transmission/rpc session-get -> alt-speed-down, alt-speed-up
- Record from:      https://github.com/khanaldd/datasettest-parity, case tremotesf-292 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The value typed for the alternative upload limit is stored as the download limit, and the upload limit stays what it was.

## Steps in the app
1. Allow or deny the notifications if Android asks.
2. Type a name, the address 10.0.2.2 and the port 17720, leave the authentication off, and save.
3. Open the Transmission settings from the list of torrents, then Server settings, then Speed.
4. Turn the alternative speed limits on.
5. Type 111 as the alternative download limit.
6. Type 222 as the alternative upload limit. This is where the bug acts: the download limit becomes 222.
7. Go back; there is no Save button, every change is sent at once.

## Neutral goal (the task without the symptom)
Connect to the Transmission server {server}. It asks for no user name and no password. Where the report gives no values, use 111 kB/s as the alternative download limit and 222 kB/s as the alternative upload limit. Then turn the server's alternative speed limits on and set them to 111 kB/s for the download and 222 kB/s for the upload.

## Expected difference
Website stores: download 111, upload 222
App (before fix) stores: download 222, upload 50 (the start value)

## Needs
Nothing but the server. The report gives no values; both agents are told 111 and 222. The proof started with the limits on and 60 for the upload;
here they are off, as on a new server, so turning them on is part of the task, as in tremotesf-53.
