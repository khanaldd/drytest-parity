# Immich #4691: Asset description ignores first character typing

- Report:           https://github.com/immich-app/immich/issues/4691 (opened 2023-10-29)
- The fix:          https://github.com/immich-app/immich/pull/4697 ("fix(mobile): first char miss in new description", merged 2023-10-29), first in 1.84.0
- APK before fix:   1.83.0, versionCode 4107 (the reporter's version)
- APK after fix:    1.84.0 (see apk-after.txt)
- Server version:   Immich 1.83.0 (as in the report)
- Server API check: GET /api/asset/assetById/{id} -> exifInfo.description
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/immich-4691 (read 2026-12-24)

## Symptom on the server (one sentence)
A first description typed for a photo loses its first letter in the field, and nothing of it is stored.

## Steps in the app (after connecting)
1. Open the photo of the pier in the timeline.
2. Show its details.
3. Press the description field.
4. Type "Alpha harbour at dawn". This is where the bug acts: the field shows "lpha harbour at dawn".
5. Leave the field.

## Neutral goal (the task without the symptom)
Sign in to the Immich server {server} with the e-mail address '{email}' and the password <<password>>. Three photos are there already, none of them with a description. Then open the photo of the pier in the timeline, show its details and write the description 'Alpha harbour at dawn'.

## Expected difference
Website stores: Alpha harbour at dawn
App (before fix) stores: no description

## Needs
An Immich server with the account tester@example.com and three photos (harbour, pier, boats) without a description. A photo that has a description already does not show the bug.
