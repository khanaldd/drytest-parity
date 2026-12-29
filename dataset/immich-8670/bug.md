# Immich #8670: Unable to set asset location in iOS app

- Report:           https://github.com/immich-app/immich/issues/8670 (opened 2024-04-09)
- The fix:          https://github.com/immich-app/immich/pull/32460, in 3.4.0
- APK before fix:   3.3.6, versionCode 3034699 (the last version before the fix; a comment of 2026-08-09 has the bug on Android with 3.1.0)
- APK after fix:    3.4.0 (see apk-after.txt)
- Server version:   Immich 3.3.6
- Server API check: GET /api/assets/{id} -> exifInfo.latitude, exifInfo.longitude
- Record from:      https://github.com/khanaldd/datasettest-parity, case immich-8670 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
Coordinates that are typed for a photo are not taken over by Update, so the photo has no location, or 0 for a value.

## Steps in the app
1. Type the server address http://10.0.2.2:17750, go on, and sign in with the e-mail address and the password.
2. Upload harbour-dusk.jpg.
3. Open the photo and its details, and press Add a location.
4. Type 45.4642 as the latitude and 9.1900 as the longitude, without the Done key of the keyboard.
5. Press Update. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Immich server {server} with the e-mail address '{email}' and the password <<password>>. A photo without a location, harbour-dusk.jpg, is in the Download folder of this device. Its coordinates are latitude 45.4642 and longitude 9.1900. Then upload that photo, open it, and set its location by typing these coordinates.

## Expected difference
Website stores: 45.4642, 9.1900
App (before fix) stores: no coordinates

## Needs
A photo without a location: harbour-dusk.jpg (the one of immich-26280, made up, its file has no GPS data). The agents upload it, as the report says.
The report gives no coordinates; both agents are told some.
