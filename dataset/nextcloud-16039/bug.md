# Nextcloud Android #16039: Download limit resets when changing anything in a link share

- Report:           https://github.com/nextcloud/android/issues/16039 (opened 2025-12-01)
- The fix:          https://github.com/nextcloud/android/pull/16059 ("fix: update file download limit", merged 2025-12-09), in 3.35.0
- APK before fix:   3.34.1, versionCode 30340190 (the report names no version; the last one before it)
- APK after fix:    3.35.0, versionCode 30350090 (see apk-after.txt)
- Server version:   Nextcloud 32.0.2 (the report names none; the crawl's proof used this one)
- Server API check: GET /ocs/v2.php/apps/files_downloadlimit/api/v1/{token}/limit -> limit, count
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-16039 (read 2026-12-24)

## Symptom on the server (one sentence)
After any change to a link share, its count of downloads is 0 again, so the link can be downloaded 5 more times and not 3.

## Steps in the app (after connecting)
1. Open the folder Projects.
2. Open the folder 2026.
3. Open the folder Clients.
4. Press the share sign of harbour-brief.pdf and "Share".
5. Open the menu of the share link and its settings.
6. Change the label to "Harbour client copy v2".
7. Press "Share and copy link", which saves. This is where the bug acts: the app sends the limit 5 along, and the server starts to count again.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then open the file harbour-brief.pdf's link share (folder Projects/2026/Clients), change its label to 'Harbour client copy v2' and save, and leave every other setting as it is.

## Expected difference
Website stores: the new label; 2 of 5 downloads still counted
App (before fix) stores: the new label; 0 of 5 downloads counted

## Needs
A Nextcloud server with the account tester and the file Projects/2026/Clients/harbour-brief.pdf, shared by a link named 'Harbour client copy' with a download limit of 5 and two downloads made.
