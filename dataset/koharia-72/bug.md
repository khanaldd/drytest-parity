# Koharia #72: Marking a book as unread in Koharia doesn't mark it unread in Komga

- Report:           https://github.com/Mister-album/Koharia/issues/72 (opened 2026-08-16 by kiriya-aoi)
- The fix:          https://github.com/Mister-album/Koharia/pull/75 (merged 2026-08-18, named in the proof), in 0.4.1
- APK before fix:   0.3.0, versionCode 6
- APK after fix:    0.4.1, versionCode 8 (see apk-after.txt)
- Server version:   Komga 1.27.1 (the report names none; the proof's version)
- Server API check: GET /api/v1/books -> readProgress.completed
- Record from:      https://github.com/khanaldd/datasettest-parity; a copy is in proof/

## Symptom on the server (one sentence)
The book was marked as unread in the app, and Komga still holds it as read to its last page.

## Steps in the app (after connecting)
1. Open the series 'Seed series'.
2. Press long on the book 'Seed volume 1'.
3. Choose Mark as unread. This is where the bug acts: nothing is sent to the server.

## Neutral goal (the task without the symptom)
Sign in to the Komga server {server} with the e-mail address '{email}' and the password <<password>>. The series 'Seed series' is there with one book, 'Seed volume 1', which has been read. Then mark the book 'Seed volume 1' as unread.

## Expected difference
Website stores: 'Seed volume 1' without reading progress
App (before fix) stores: 'Seed volume 1' still read (completed, page 6)

## Needs
A Komga server with the account and a library with the series 'Seed series' and its one book 'Seed volume 1' of 6 pages, marked as read. The report starts from a book that has been read, so the server has it.
