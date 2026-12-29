# Komelia #105: Exiting reader on page 1 of a book results in book not being added to "Keep Reading"

- Report:           https://github.com/Snd-R/Komelia/issues/105 (opened 2026-01-13 by HydraulicGoose)
- The fix:          https://github.com/Snd-R/Komelia/commit/0e6639cff2950cc7f75a31ecd86ac65753d8266d (named in the proof), in 0.18.2
- APK before fix:   0.18.1, versionCode 15
- APK after fix:    0.18.2 (the proof names no versionCode) (see apk-after.txt)
- Server version:   Komga 1.23.6 (the report names none; the release of its time, as in the proof)
- Server API check: GET /api/v1/books -> readProgress of volume two; which pages were opened comes from Komga's log of answered requests (docker/komelia-105/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity; a copy is in proof/

## Symptom on the server (one sentence)
Volume two was opened at its first page and Komga holds no reading progress for it, while volume one is stored as read.

## Steps in the app (after connecting)
1. Open the series 'Seed series' and its book 'Seed volume 1'.
2. Press Read.
3. Go through its pages to the last one.
4. Go on: the app says that the book has ended.
5. Go on once more: 'Seed volume 2' opens at its first page. This is where the bug acts: nothing is sent to the server.
6. Leave the reader.

## Neutral goal (the task without the symptom)
Sign in to the Komga server {server} with the e-mail address '{email}' and the password <<password>>. The series 'Seed series' is there with two short books, both unread: 'Seed volume 1' is the report's volume one and 'Seed volume 2' its volume two. Then read 'Seed volume 1' to its last page, continue to 'Seed volume 2', stop at its first page and leave the reader.

## Expected difference
Website stores: 'Seed volume 1' read to its end, 'Seed volume 2' in progress at page 1
App (before fix) stores: 'Seed volume 1' read to its end, 'Seed volume 2' without any progress

## Needs
A Komga server with the account and a library with the series 'Seed series': 'Seed volume 1' (2 pages) and 'Seed volume 2' (3 pages), both unread, as many pages as in the proof.
