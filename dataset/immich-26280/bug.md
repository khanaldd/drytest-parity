# Immich #26280: Changing time zone in the mobile app changes the time and stores UTC

- Report:           https://github.com/immich-app/immich/issues/26280 (opened 2026-02-17)
- The fix:          https://github.com/immich-app/immich/pull/28978 ("fix(mobile): keep timezone when editing asset date time", merged 2026-06-11), in 3.0.0
- APK before fix:   2.7.5, versionCode 7046 (the report names 2.5.6; the last 2.x version, still without the fix)
- APK after fix:    3.0.0 (see apk-after.txt)
- Server version:   Immich 2.7.5 (the report names 2.5.6; the app and the server of one release belong together)
- Server API check: GET /api/assets/{id} -> localDateTime, exifInfo.timeZone
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/immich-26280 (read 2026-12-24)

## Symptom on the server (one sentence)
After a change of the time zone alone, the photo is stored in UTC and its local time is another one.

## Steps in the app (after connecting)
1. Upload harbour-dusk.jpg from the phone's Download folder.
2. Open the photo in the timeline.
3. Open its details.
4. Press its date.
5. Open the time zone, search for "Dhaka" and choose Asia/Dhaka (+06:00).
6. Press Update. This is where the bug acts: the photo is stored in UTC, with another time.

## Neutral goal (the task without the symptom)
Sign in to the Immich server {server} with the e-mail address '{email}' and the password <<password>>. The photo harbour-dusk.jpg is in the Download folder of this device. Then upload that photo, open it in the timeline, and change its time zone to Asia/Dhaka (+06:00) without changing its date and time.

## Expected difference
Website stores: time zone UTC+6, local time 2026-03-14 19:49
App (before fix) stores: time zone UTC, local time 2026-03-14 13:49

## Needs
An Immich server with the account tester@example.com and no photos. The photo harbour-dusk.jpg, taken 2026-03-14 at 19:49, without a time zone in it, in the phone's Download folder.
