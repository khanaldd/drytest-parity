# Paperless Mobile #120: Filename truncated when PDF with "." in name is shared to Paperless mobile

- Report:           https://github.com/astubenbord/paperless-mobile/issues/120 (opened 2023-02-23)
- The fix:          https://github.com/astubenbord/paperless-mobile/pull/126 ("fix: Fix filepath splitting"), in 2.0.8
- APK before fix:   2.0.6, versionCode 4023
- APK after fix:    2.0.8, versionCode 4024 (see apk-after.txt)
- Server version:   Paperless-ngx 1.12.2
- Server API check: GET /api/documents/ -> title and original_file_name
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/paperless-mobile-120 (read 2026-12-23)

## Symptom on the server (one sentence)
The document Kassenbon_2023-02-23_05.29.pdf, sent from the app with the title it offers, is stored under the title 29.

## Steps in the app (after connecting)
1. Open the Scanner page.
2. Choose to upload a document from this device.
3. Pick Kassenbon_2023-02-23_05.29.pdf. This is where the bug acts: the title 29 is offered.
4. Tap Upload.

## Neutral goal (the task without the symptom)
Sign in to the Paperless server {server} as the user '{username}' with the password <<password>>. Then upload the document Kassenbon_2023-02-23_05.29.pdf from this device, with the title and file name that are offered.

## Expected difference
Website stores: the title Kassenbon_2023-02-23_05.29
App (before fix) stores: the title 29

## Needs
A Paperless-ngx server with the account tester, the correspondent 'Parity Receipts', the document type 'Receipt', the tag 'parity-120' and no document. The PDF is in the phone's Download folder; the website gets the same file in its file chooser. The report shares the file from another app; the tests stay in the app, so its own upload from the device is the way there.
