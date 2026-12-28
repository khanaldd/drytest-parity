# Nextcloud Talk #2280: Rename shared file if one with same file name already exists

- Report:           https://github.com/nextcloud/talk-android/issues/2280 (opened 2022-08-06)
- The fix:          PR #2351 (a maintainer: "fixed with PR #2351"), first in 15.0.0
- APK before fix:   14.1.0, versionCode 140010090
- APK after fix:    15.0.0, versionCode 150000090 (see apk-after.txt)
- Server version:   Nextcloud 24.0.12 with Talk 14.0.3 (the report names 24.3 and 14.0.3; the crawl's proof found 24.0.3 refused by the app)
- Server API check: GET /ocs/v2.php/apps/spreed/api/v1/chat/{token} -> messages -> messageParameters.file.id
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-talk-2280 (read 2026-12-24)

## Symptom on the server (one sentence)
Two messages of the conversation show one and the same stored file: the second picture replaced the first, because both are named timetable.png.

## Steps in the app (after connecting)
1. Open the conversation "Timetable".
2. Press the paper clip and "Upload from device".
3. Pick timetable.png in the folder Monday.
4. Confirm the sending.
5. Press the paper clip and "Upload from device" again.
6. Pick timetable.png in the folder Tuesday.
7. Confirm the sending. This is where the bug acts: the second file replaces the first one on the server.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then, in the conversation 'Timetable', send the picture timetable.png of the folder Monday, and after it the picture timetable.png of the folder Tuesday.

## Expected difference
Website stores: two files, timetable.png and a renamed one; each message shows its own picture
App (before fix) stores: one file timetable.png with the second picture; both messages show it

## Needs
A Nextcloud server with the account tester and the empty Talk conversation 'Timetable', and the folder Talk among the account's files. Two different pictures, both named timetable.png, in the folders Monday and Tuesday of the phone's Download folder.
