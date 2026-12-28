# Squeezer #694: Failed setting up new Alarm Clock

- Report:           https://github.com/kaaholst/android-squeezer/issues/694 (opened 2021-04-24 by Legitwarrior)
- The fix:          https://github.com/kaaholst/android-squeezer/commit/4e177b2ac55292eeda523aa4099c0067b5c2ae7a (hours were multiplied by 60 instead of 3600), in 2.2.5
- APK before fix:   2.2.4, versionCode 97
- APK after fix:    2.2.5, versionCode 100 (see apk-after.txt)
- Server version:   Logitech Media Server 8.2.0
- Server API check: POST /jsonrpc.js slim.request [player, ["alarms", "0", "10", "filter:all"]] -> time in seconds after midnight
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/squeezer-694 (read 2026-12-23)

## Symptom on the server (one sentence)
An alarm set for 9:00 in the app is stored for 540 seconds after midnight (00:09) instead of 32400 (9:00).

## Steps in the app (after connecting)
1. Open Settings.
2. Open Alarm Clock.
3. Add an alarm.
4. Choose 9 hours.
5. Choose 00 minutes.
6. Confirm. This is where the bug acts.

## Neutral goal (the task without the symptom)
Connect to the music server {server}. It asks for no user name and no password. Its player is named 'ParityPlayer'. Then set a new alarm for 9:00 on the player 'ParityPlayer'.

## Expected difference
Website stores: one alarm at 32400 seconds after midnight (9:00)
App (before fix) stores: one alarm at 540 seconds after midnight (00:09)

## Needs
A Logitech Media Server without account and one connected software player, ParityPlayer, without alarms; the server's first-start questions are answered.
