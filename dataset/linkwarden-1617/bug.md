# Linkwarden #1617: Can't add/create a new tag to a link from android app

- Report:           https://github.com/linkwarden/linkwarden/issues/1617 (opened 2026-02-25 by arqueon)
- The fix:          release apk-v1.2.3, 'Added the ability to create tags while editing links'
- APK before fix:   1.2.1, versionCode 61
- APK after fix:    1.2.3, versionCode 69 (see apk-after.txt)
- Server version:   Linkwarden 2.14.1
- Server API check: GET /api/v1/links -> tags[].name
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/linkwarden-1617; a copy is in proof/

## Symptom on the server (one sentence)
The link is saved with its new name, collection and description, and it has no tag: the app offers no way to make the tag that was typed.

## Steps in the app (after connecting)
1. Open the list of links and the saved link Example Domain.
2. Open its menu and choose Edit Link.
3. Change the name, and pick the collection Reading Parity.
4. Open the tags and type Nature. The app shows "No tags match" and nothing to add it with. This is where the bug acts.
5. Go back, type the description and save.

## Neutral goal (the task without the symptom)
Sign in to the Linkwarden server {server} as the user '{username}' with the password <<password>>. Then edit the saved link 'Example Domain' (https://example.com/parity-linkwarden-1617): name it 'Parity Linkwarden 1617', put it into the collection 'Reading Parity', give it the new tag 'Nature' and the description 'Tag creation check', and save it.

## Expected difference
Website stores: the link with the tag Nature
App (before fix) stores: the same link without a tag

## Needs
A Linkwarden server with the account tester, the collection Reading Parity and one saved link, Example Domain (https://example.com/parity-linkwarden-1617), without tags. No tag exists. The link is there because this version of the app has no button for a new one, and the report begins with an existing link.
