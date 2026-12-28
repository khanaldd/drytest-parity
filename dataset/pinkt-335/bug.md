# Pinkt #335: "Mark as read on open" and "Edit bookmark" options on Linkding 1.36.0 are broken

- Report:           https://github.com/fibelatti/pinboard-kotlin/issues/335 (opened 2024-10-04)
- The fix:          https://github.com/fibelatti/pinboard-kotlin/releases/tag/v3.2 ("Linkding - Fixed 'mark as read' not working (#335)"; the app did not send the field unread), in 3.2.0
- APK before fix:   3.1.1, versionCode 3010100
- APK after fix:    3.2.0, versionCode 3020000 (see apk-after.txt)
- Server version:   linkding 1.36.0
- Server API check: GET /api/bookmarks/ -> unread
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/pinkt-335 (read 2026-12-23)

## Symptom on the server (one sentence)
After a bookmark is taken out of Read Later in the app, the server still has it as unread.

## Steps in the app (after connecting)
1. Add a bookmark with Read later turned on.
2. Turn on 'Mark as read on open' in the settings and open the bookmark; or long-press it and choose 'Remove from Read Later'; or edit it and turn Read later off. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the linkding server {server} as the user '{username}' with the password <<password>>. Then add a bookmark that is marked to be read later, and then mark it as read.

## Expected difference
Website stores: the bookmark has unread false
App (before fix) stores: the bookmark has unread true

## Needs
A linkding server with the account tester, its API token, and no bookmark. It does not check addresses, so any made-up one may be used.
