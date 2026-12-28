# Shiori client #49: Archive not being created

- Report:           https://github.com/DesarrolloAntonio/Shiori-Android-Client/issues/49 (opened 2024-10-16 by Cyberes)
- The fix:          commit 7f63bc68b0a00cec4a4042661c914f5539eabf49 (the app sent createArchive, the server reads create_archive), in 1.50.20
- APK before fix:   1.50.10, versionCode 48
- APK after fix:    1.50.20, versionCode 49 (see apk-after.txt)
- Server version:   Shiori 1.7.2
- Server API check: GET /api/bookmarks -> hasArchive
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/shiori-49 (read 2026-12-23)

## Symptom on the server (one sentence)
A page that the app saves with 'Create archive' turned on has no archive on the server.

## Steps in the app (after connecting)
1. Open the settings and turn on Create archive.
2. Go back and add a bookmark by hand.
3. Type the address of a page.
4. Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Shiori server {server} as the user '{username}' with the password <<password>>. Then save the page https://example.com/ as a new bookmark with an archive; the app has the setting 'Create archive' for this.

## Expected difference
Website stores: the bookmark has hasArchive true
App (before fix) stores: the bookmark has hasArchive false

## Needs
A Shiori server with the account tester and no bookmark. The server fetches the saved page from the internet to make the archive. The server's own setting for archives stays as it comes, as in the crawl's proof.
