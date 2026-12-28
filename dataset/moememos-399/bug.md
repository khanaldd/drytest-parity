# Moe Memos #399: Posting a memo with an image while online uploads the image twice

- Report:           https://github.com/mudkipme/MoeMemosAndroid/issues/399 (opened 2026-10-06)
- The fix:          https://github.com/mudkipme/MoeMemosAndroid/pull/400 ("fix: duplicate resource upload when saving memos"), in 2.0.6
- APK before fix:   2.0.5, versionCode 50
- APK after fix:    2.0.6, versionCode 51 (see apk-after.txt)
- Server version:   Memos 0.30.0 (the report's 0.31.0 stood behind the proxy Mortis; app 2.0.5 accepts servers up to 0.30)
- Server API check: GET /api/v1/attachments -> each stored file and the memo it belongs to
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/moememos-399 (read 2026-12-23)

## Symptom on the server (one sentence)
After one memo with one image is posted from the app, the server holds the image twice: once with the memo and once without any memo.

## Steps in the app (after connecting)
1. Start a new memo.
2. Type a text.
3. Tap Add Image.
4. Choose the picture parity-image.png.
5. Tap Post. This is where the bug acts: the picture is uploaded again.

## Neutral goal (the task without the symptom)
Sign in to the Memos server {server} as the user '{username}' with the password <<password>>. Then post a memo with a short text and the picture parity-image.png.

## Expected difference
Website stores: one stored file, which belongs to the memo
App (before fix) stores: two stored files with the same name: one belongs to the memo, one to none

## Needs
A Memos server with the account tester and no memo and no file. The picture parity-image.png is in the phone's Download folder; the website gets the same file in its file chooser.
