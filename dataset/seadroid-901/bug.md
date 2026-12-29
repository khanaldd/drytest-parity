# Seadroid #901: Cannot see shared link, it creates everytime a new one

- Report:           https://github.com/haiwen/seadroid/issues/901 (opened 2021-07-13 by Schroeffu)
- The fix:          release 2.2.46, commit 61761ebdd4 (PR #937): a link that is there is used again
- APK before fix:   2.2.45, versionCode 120
- APK after fix:    2.2.46, versionCode 121 (see apk-after.txt)
- Server version:   Seafile 9.0.10
- Server API check: GET /api/v2.1/share-links/ -> token, compared before and after the second sharing
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/seadroid-901; a copy is in proof/

## Symptom on the server (one sentence)
Sharing the file a second time takes its first share link away and makes another one: the link that was given to others no longer works.

## Steps in the app (after connecting)
1. Open the library Parity901 and its folder ParityFolder901.
2. Open the menu of report-parity901.txt and choose Share, then Share link.
3. Choose Copy link: the app makes the link and copies it.
4. Open the menu of the same file and choose Share, Share link and Copy link again. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Seafile server {server} with the email '{email}' and the password <<password>>. Then open the library 'Parity901' and its folder 'ParityFolder901', share the file 'report-parity901.txt' with a share link (no password) and copy the link. After that choose to share the same file with a share link once more, and copy the link again.

## Expected difference
Website stores: one share link, the same after the second sharing
App (before fix) stores: one share link, another one than after the first sharing

## Needs
A Seafile server with the account tester@example.com and the library Parity901; its folder ParityFolder901 holds the empty text file report-parity901.txt. There is no share link. The report shares a file that is there.
