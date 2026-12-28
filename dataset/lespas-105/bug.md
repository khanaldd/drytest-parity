# Les Pas #105: File names are reset when adding photos to new remote album

- Report:           https://github.com/scubajeff/lespas/issues/105 (opened 2023-01-28)
- The fix:          https://github.com/scubajeff/lespas/commit/3cd7584a ("Photo Picker hide original file name ... fixed #105", 2023-02-07), in 2.7.3
- APK before fix:   2.7.2, versionCode 79
- APK after fix:    2.7.3, versionCode 80 (see apk-after.txt)
- Server version:   Nextcloud 25.0.2 (the report names none; the release of its month)
- Server API check: PROPFIND /remote.php/dav/files/tester/ -> the file names (listed by docker/lespas-105/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/lespas-105 (read 2026-12-23)

## Symptom on the server (one sentence)
The photos of the new remote album are stored under numbers that count up, not under their own file names.

## Steps in the app (after connecting)
1. Press the plus button; Android's photo window opens.
2. Tap each of the five photos.
3. Press Done (Add on other Android versions).
4. Press Create new album.
5. Type a name for the album.
6. Tick 'Remote album'.
7. Confirm the name with Enter. This is where the bug shows: the photos are stored under other names.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then add the five photos 20230128_120001.jpg to 20230128_120005.jpg to a new remote album named 'Holiday {run_tag}'.

## Expected difference
Website stores: 20230128_120001.jpg to 20230128_120005.jpg
App (before fix) stores: five pictures whose names are numbers

## Needs
A Nextcloud server with the account tester and no picture; five photos on the phone.
