# Paperless Mobile #596: Document editing form does not respect device / server date format, timezone

- Report:           https://github.com/astubenbord/paperless-mobile/issues/596 (opened 2026-03-26 by nroach44)
- The fix:          the date fix came with 4.3.2 (the maintainer's comment; PR #550), the date format after it (PR #599)
- APK before fix:   4.0.1, versionCode 5503
- APK after fix:    4.3.5, versionCode 6903 (see apk-after.txt)
- Server version:   Paperless-ngx 2.20.13
- Server API check: GET /api/documents/ -> created
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/paperless-mobile-596; a copy is in proof/

## Symptom on the server (one sentence)
The document is stored with the day before the date that was set.

## Steps in the app (after connecting)
1. Open Documents and the document Harbour crane invoice.
2. Choose to edit it.
3. Set the date to 26 March 2026, with the calendar or by typing.
4. Save. This is where the bug acts: the date is sent in another time zone.

## Neutral goal (the task without the symptom)
Sign in to the Paperless server {server} as the user '{username}' with the password <<password>>. Then change the date of the document 'Harbour crane invoice' to 26 March 2026 and save it.

## Expected difference
Website stores: the date 2026-03-26
App (before fix) stores: the date 2026-03-25

## Needs
A Paperless-ngx server in UTC with the account tester, which shows dates in ISO 8601, and one document, Harbour crane invoice, dated 20 March 2026. The phone's time zone is Australia/Perth, the reporter's.
