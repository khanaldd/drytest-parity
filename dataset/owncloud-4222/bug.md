# ownCloud #4222: Conflict in copy: File without extension

- Report:           https://github.com/owncloud/android/issues/4222 (opened 2023-11-20)
- The fix:          https://github.com/owncloud/android/pull/4294 ("Conflict in copy with files without extension: #4222"), in 4.2.0
- APK before fix:   4.1.1, versionCode 41000100
- APK after fix:    4.2.0, versionCode 42000000 (see apk-after.txt)
- Server version:   ownCloud 10.13.4
- Server API check: PROPFIND /remote.php/dav/files/tester/ -> the names of the files
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/owncloud-4222 (read 2026-12-23)

## Symptom on the server (one sentence)
After a file without an extension is copied into its own folder with 'keep both', the server has no second file.

## Steps in the app (after connecting)
1. Open the folder Parity Files 4222.
2. Select the file parity-notes.
3. Open the menu and choose Copy.
4. Leave the folder as it is and confirm.
5. Choose Keep both. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the ownCloud server {server} as the user '{username}' with the password <<password>>. Then in the folder 'Parity Files 4222', copy the file 'parity-notes' into the same folder and keep both files.

## Expected difference
Website stores: a second file next to parity-notes, with a number in its name
App (before fix) stores: only parity-notes: the copy is missing

## Needs
An ownCloud server with the account tester, the folder 'Parity Files 4222' with the file parity-notes (no extension) and the empty folder 'Archive 4222'. The same file is in the phone's Download folder and in the website's file chooser. The crawl's proof reached the website's result by downloading the file and uploading it again, because ownCloud 10's web page has no copy action.
