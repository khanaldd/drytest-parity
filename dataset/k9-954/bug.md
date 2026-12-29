# K-9 Mail #954: Attachments not rendered, lost upon saving draft

- Report:           https://github.com/thunderbird/thunderbird-android/issues/954 (opened 2015-12-15 by patricktokeeffe)
- The fix:          pull request #11558, in 25.0 (the whole message is fetched when a draft is edited)
- APK before fix:   24.0, versionCode 39046
- APK after fix:    25.0 (see apk-after.txt)
- Server version:   Dovecot 2.3.21.1, Roundcube 1.6.22
- Server API check: IMAP, the draft in the folder Drafts -> its attachment
- Record from:      https://github.com/khanaldd/datasettest-parity, the proof is in proof/ (read 2026-12-28)

## Symptom on the server (one sentence)
After the draft was opened and saved in the app, the draft on the server has no attachment any more.

## Steps in the app (after connecting)
1. Open the folder Drafts and load its messages.
2. Open the draft from the other mail program.
3. Add a sentence to its text.
4. Open the menu and choose Save as draft. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the mailbox '{username}' with the password <<password>>. A draft with an attachment, 'Troubleshooting data for the help desk', was written in another mail program and is in the folder Drafts already: use it. Then open this draft, add the sentence 'Please answer by Friday' to its text and save it as a draft again.

## Expected difference
Website stores: the changed draft with its attachment
App (before fix) stores: the changed draft without the attachment

## Needs
The mailbox tester@example.test. Its folder Drafts holds one draft that another mail program wrote: 'Troubleshooting data for the help desk' with the attachment profile-log.zip (120,000 bytes; the whole message is larger than the 128 KiB that the app fetches by default). All other folders are empty.
