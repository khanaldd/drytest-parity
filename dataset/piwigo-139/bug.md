# Piwigo NG #139: Problem with adding multiple tags on uploading photos

- Report:           https://github.com/Piwigo/piwigo-flutter-app/issues/139 (opened 2023-02-06 by kav72)
- The fix:          release 2.0.1-beta, commit f607a80: the tags' numbers are sent as one list
- APK before fix:   1.2.1, versionCode 121
- APK after fix:    2.0.1-beta, versionCode 201 (see apk-after.txt)
- Server version:   Piwigo 13.3.0
- Server API check: pwg.images.getInfo -> tags[].name
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/piwigo-139; a copy is in proof/

## Symptom on the server (one sentence)
The uploaded photo has one of the three tags that were picked.

## Steps in the app (after connecting)
1. Open the album Parity Album and choose to upload a photo.
2. Pick harbour-boats.jpg.
3. Choose Select a Tag, pick the three tags and confirm.
4. Let everybody see the photo.
5. Upload. This is where the bug acts: only one tag arrives.

## Neutral goal (the task without the symptom)
Sign in to the Piwigo server {server} (http, not https) as the user '{username}' with the password <<password>>. The photo for the upload, harbour-boats.jpg, is on this device in the folder Download. Then upload it into the album 'Parity Album' with the tags 'parity-tag-1', 'parity-tag-2' and 'parity-tag-3', which exist already, and let everybody see it.

## Expected difference
Website stores: the photo with three tags
App (before fix) stores: the photo with one tag

## Needs
A Piwigo server with the account tester, the public album Parity Album with one photo without tags (the app does not show an empty album), and the tags parity-tag-1, parity-tag-2, parity-tag-3 and parity-tag-4-unused. harbour-boats.jpg is in the phone's Download folder.
