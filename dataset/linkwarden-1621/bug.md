# Linkwarden #1621: Android app share function saves a previously saved link

- Report:           https://github.com/linkwarden/linkwarden/issues/1621 (opened 2026-03-06 by ellingson17)
- The fix:          commit f64c8bea (stop a share from being saved again when android reopens the app), in 1.4.6; the release does not name the report
- APK before fix:   1.4.5, versionCode 89
- APK after fix:    1.4.6, versionCode 90 (see apk-after.txt)
- Server version:   Linkwarden 2.17.0
- Server API check: GET /api/v1/links -> how many links have the address of the first page
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/linkwarden-1621; a copy is in proof/

## Symptom on the server (one sentence)
Sharing a second page saves the page that was shared before once more, and not the second one.

## Steps in the app (after connecting)
1. Open the first page in Chrome and share it with the app. It is saved.
2. Leave the app. Android ends it in the background and keeps its place in the list of open apps.
3. Open the second page in Chrome and share it with the app. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Linkwarden server {server} as the user '{username}' with the password <<password>>. Then save the page https://example.com/parity-linkwarden-1621-a, and after it the page https://example.com/parity-linkwarden-1621-b; on the phone, share each of them from Chrome to the app.

## Expected difference
Website stores: each page once
App (before fix) stores: the first page twice and the second one not at all, until it is shared again

## Needs
A Linkwarden server with the account tester and no link. On the phone: Chrome, and a way to end the app in the background as Android does (validation.md).
