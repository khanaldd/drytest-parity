# Nextcloud Android #7925: Shares wrong folder

- Report:           https://github.com/nextcloud/android/issues/7925 (opened 2021-02-03 by Jebop)
- The fix:          https://github.com/nextcloud/android/pull/7992 ("Fix wrong sharing behavior", merged 2021-02-24), in 3.15.1
- APK before fix:   3.15.0, versionCode 30150090
- APK after fix:    3.15.1, versionCode 30150190 (see apk-after.txt)
- Server version:   Nextcloud 20.0.6
- Server API check: GET /ocs/v2.php/apps/files_sharing/api/v1/shares -> path
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-7925 (read 2026-12-23)

## Symptom on the server (one sentence)
The share that was made for a folder inside another folder opens the outer folder.

## Steps in the app (after connecting)
1. Press the plus button and New folder, name the folder and create it.
2. Open the new folder.
3. Press the plus button and New folder, name the second folder and create it. The app opens it.
4. Go back to the first folder.
5. Open the share page of the second folder (its share symbol, or a long press and Share).
6. Type an e-mail address in the search field.
7. Choose the e-mail address in the list that opens. This is where the bug acts: the first folder is shared.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then make a folder 'Garden {run_tag}' and in it a folder 'Photos {run_tag}', and share the inner folder 'Photos {run_tag}' with the e-mail address 'guest@example.invalid'.

## Expected difference
Website stores: a share of the inner folder ("/A/B")
App (before fix) stores: a share of the outer folder ("/A")

## Needs
A Nextcloud server with the account tester, with a sender address for e-mail and nothing shared yet.
