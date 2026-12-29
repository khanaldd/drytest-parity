# Koharia #100: In "Long Strip" reading mode the progress is not sent to the server if you scroll to a new volume

- Report:           https://github.com/Mister-album/Koharia/issues/100 (opened 2026-09-25 by miracle152005)
- The fix:          in 0.6.0: the progress check also runs when a preloaded volume is scrolled into (the developer's comment in bug-report.txt; no commit is named)
- APK before fix:   0.5.0, versionCode 11
- APK after fix:    0.6.0, versionCode 12 (see apk-after.txt)
- Server version:   Komga 1.27.1 (the reporter's)
- Server API check: GET /api/v1/books -> readProgress of the second volume; which pages were opened comes from Komga's log of answered requests (docker/koharia-100/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity; a copy is in proof/

## Symptom on the server (one sentence)
The second volume was read up to its page 4 and Komga holds no reading progress for it, while the first volume's progress is stored.

## Steps in the app (after connecting)
1. Open the series 'Seed series' and its book 'Seed volume 1'; the reader opens.
2. Tap the middle of the page, open the reader's settings and choose Long strip, then Apply.
3. Scroll through the six pages of 'Seed volume 1'.
4. Scroll on into 'Seed volume 2'. This is where the bug acts: the check that allows the app to send progress does not run for this volume.
5. Scroll to page 4 of 'Seed volume 2'.
6. Leave the reader.

## Neutral goal (the task without the symptom)
Sign in to the Komga server {server} with the e-mail address '{email}' and the password <<password>>. The series 'Seed series' is there with two unread books of 6 pages each. Start with 'Seed volume 1'; the next one is 'Seed volume 2': read it up to its page 4, then leave the reader. Then set the reading mode to Long Strip, read 'Seed volume 1' to its end, scroll on into 'Seed volume 2' up to its page 4, and leave the reader.

## Expected difference
Website stores: 'Seed volume 1' read to its end, 'Seed volume 2' in progress at page 4 (the fixed app in the proof: page 5, it had scrolled further)
App (before fix) stores: 'Seed volume 1' with its progress, 'Seed volume 2' without any

## Needs
A Komga server with the account and a library with the series 'Seed series': 'Seed volume 1' and 'Seed volume 2' of 6 pages each, both unread, as in the proof.
