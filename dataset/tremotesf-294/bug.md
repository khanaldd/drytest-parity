# Tremotesf #294: ▶️/"Start Now" Reversed

- Report:           https://github.com/equeim/tremotesf-android/issues/294 (opened 2024-05-04)
- The fix:          https://github.com/equeim/tremotesf-android/commit/a114194428c1ba104407f546c5bd47b6fb633a3c, in 2.11.0
- APK before fix:   2.10.2, versionCode 4057 (the last version before the fix; the report names none)
- APK after fix:    2.11.0 (see apk-after.txt)
- Server version:   Transmission 4.0.5
- Server API check: POST /transmission/rpc torrent-get -> status of parity-second
- Record from:      https://github.com/khanaldd/datasettest-parity, case tremotesf-294 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
"Start now" sends the plain start, so with a full download queue the torrent waits (state 3) and does not download (state 4).

## Steps in the app
1. Allow or deny the notifications if Android asks.
2. Type a name, the address 10.0.2.2 and the port 17730, leave the authentication off, and save.
3. Press parity-second long: a bar appears at the top.
4. Open More options in that bar.
5. Press Start now. This is where the bug acts.

## Neutral goal (the task without the symptom)
Connect to the Transmission server {server}. It asks for no user name and no password. It downloads one torrent at a time: parity-active is being downloaded, and parity-second is stopped. Then start the torrent parity-second at once, past the download queue, while parity-active goes on.

## Expected difference
Website stores: parity-second downloads (state 4), past the queue
App (before fix) stores: parity-second waits in the queue (state 3)

## Needs
A download queue that is full, as the report says, and a second torrent that is stopped: for one that already waits in the queue the app offers
no "Start now" (the second part of the report). An agent cannot make either from the report alone.
