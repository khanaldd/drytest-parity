# Docspell Share #31: Filename not recognized

- Report:           https://github.com/docspell/android-client/issues/31 (opened 2021-07-07)
- The fix:          https://github.com/docspell/android-client/pull/58, in 0.7.0; the proof used 0.8.0, the first one after it that takes a plain http address
- APK before fix:   0.4.0, versionCode 4 (the last version before the fix that takes a plain http address; the report names none)
- APK after fix:    0.8.0 (see apk-after.txt)
- Server version:   Docspell 0.34.0
- Server API check: GET /api/v1/sec/item/search -> name (docker/docspell-31/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, case docspell-31 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The document is stored under the number that the phone has for the file, not under the file's name.

## Steps in the app
1. Add the upload address http://10.0.2.2:17650/api/v1/open/upload/item/phone-upload under a name.
2. Open the Files app and find 2021-05-18-hotel-recipe.pdf in Download.
3. Share it to Docspell Share.
4. Upload it. This is where the bug acts: the app sends the last part of the file's internal address as its name.

## Neutral goal (the task without the symptom)
Sign in to the Docspell server {server} as the user '{username}' with the password <<password>>. The document for the upload, 2021-05-18-hotel-recipe.pdf, is on this device. Then upload that document and wait until it is in the list of items.

## Expected difference
Website stores: the name 2021-05-18-hotel-recipe
App (before fix) stores: a name made from the phone's number for the file

## Needs
An account with one upload address ('source'), as Docspell Share has no sign-in; its number is fixed by the recipe so that the task can name
it. A PDF on the phone. The report's file name has spaces; here it has hyphens, because the tool's message to the phone about a new file
does not quote spaces.
