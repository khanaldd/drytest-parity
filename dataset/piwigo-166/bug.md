# Piwigo NG #166: Photos uploaded from Piwigo NG aren't importing with metadata

- Report:           https://github.com/Piwigo/piwigo-flutter-app/issues/166 (opened 2023-08-08 by nugget210)
- The fix:          release 2.2.1 (the maintainer's comment)
- APK before fix:   2.2.0, versionCode 220
- APK after fix:    2.2.1, versionCode 221 (see apk-after.txt)
- Server version:   Piwigo 13.3.0
- Server API check: pwg.images.getInfo -> date_creation, latitude, longitude
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/piwigo-166; a copy is in proof/

## Symptom on the server (one sentence)
The uploaded photo has no creation date and no place, although its file has both.

## Steps in the app (after connecting)
1. Open the album Parity Album and choose to upload a photo.
2. Pick harbour-walk.jpg.
3. Upload. This is where the bug acts: the copy that is sent has lost its data.

## Neutral goal (the task without the symptom)
Sign in to the Piwigo server {server} (http, not https) as the user '{username}' with the password <<password>>. The photo for the upload, harbour-walk.jpg, is on this device in the folder Download. Then upload it into the album 'Parity Album'.

## Expected difference
Website stores: the photo with its date, 2023-05-17 12:34:56, and its place
App (before fix) stores: the photo without a date

## Needs
A Piwigo server with the account tester and the public album Parity Album with one photo (the app does not show an empty album) that has its own date and place. harbour-walk.jpg is in the phone's Download folder; its EXIF data hold the date 2023-05-17 12:34:56 and the place 51.5 N, 0.125 E.
