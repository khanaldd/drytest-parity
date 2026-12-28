# Paperless Mobile #303: Marking an inbox document as seen unsets the owner property

- Report:           https://github.com/astubenbord/paperless-mobile/issues/303 (opened 2023-11-13 by agrmohit)
- The fix:          in 3.1.4 (the developer on 2023-12-12: "Should be resolved in the latest version"; the reporter confirmed it the next day)
- APK before fix:   3.1.1, versionCode 4055
- APK after fix:    3.1.4, versionCode 4058 (see apk-after.txt)
- Server version:   Paperless-ngx 1.17.4
- Server API check: GET /api/documents/ -> owner
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/paperless-mobile-303 (read 2026-12-23)

## Symptom on the server (one sentence)
A document that was marked as seen in the app's Inbox by swiping left has no owner any more.

## Steps in the app (after connecting)
1. Open the Scanner page.
2. Choose to upload a document from this device and pick Electricity-November.pdf.
3. Upload it. Paperless stores it with the inbox tag and the account as its owner.
4. Open the Inbox tab.
5. Swipe the document to the left. This is where the bug acts: the inbox tag goes, and the owner too.

## Neutral goal (the task without the symptom)
Sign in to the Paperless server {server} as the user '{username}' with the password <<password>>. The document for the upload, Electricity-November.pdf, is on this device. Then upload that document, and once it is in the Inbox mark it there as seen.

## Expected difference
Website stores: the document without the inbox tag, its owner still tester
App (before fix) stores: the document without the inbox tag and without an owner

## Needs
A Paperless-ngx server with the account tester, the inbox tag 'inbox', which Paperless gives to every new document, the tag 'household', the correspondent 'Parity Energy' and the document type 'Invoice', and no document. Electricity-November.pdf is in the phone's Download folder; the website gets the same file in its file chooser. The report's first step, the upload, is part of the task: in the app's runs it is made in the app.
