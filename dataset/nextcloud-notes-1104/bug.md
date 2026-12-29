# Nextcloud Notes #1104: When creating a note named "2021-03-24 - Example title", the separator dash is removed

- Report:           https://github.com/nextcloud/notes-android/issues/1104 (opened 2021-03-24)
- The fix:          in 3.4.1 (the maintainer's comment on the report)
- APK before fix:   3.2.2, versionCode 3002002 (the version of the report)
- APK after fix:    3.4.1 (see apk-after.txt)
- Server version:   Nextcloud 17.0.10 with the Notes app 3.6.4
- Server API check: GET /index.php/apps/notes/api/v1/notes -> title, content
- Record from:      https://github.com/khanaldd/datasettest-parity, case nextcloud-notes-1104 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The note is stored under the name '2021-03-24 Example note title', without the dash that its first line has.

## Steps in the app
1. Open Notes and choose the account of the Nextcloud app that is on the phone; let Notes use it.
2. Press the button for a new note.
3. Type '2021-03-24 - Example note title' as the first line and a short text below it.
4. Go back to the list of notes. This is where the bug acts: the note is saved without the dash in its name.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then make a new note in Notes with the title '2021-03-24 - Example note title' as its first line and a short text below it, and save it.

## Expected difference
Website stores: the name '2021-03-24 - Example note title'
App (before fix) stores: the name '2021-03-24 Example note title'

## Needs
An account without a note, and the Nextcloud app signed in on the phone before the run (Notes has no sign-in of its own). The report's
versions are used on both sides.
