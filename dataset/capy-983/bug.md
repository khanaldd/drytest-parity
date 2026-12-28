# Capy Reader #983: Re-viewed items get marked as unread on refresh

- Report:           https://github.com/jocmp/capyreader/issues/983 (opened 2025-03-21)
- The fix:          https://github.com/jocmp/capyreader/pull/985 ("Don't send edit-tag if unchanged"), in 2025.03.1118
- APK before fix:   2025.03.1117, versionCode 1117
- APK after fix:    2025.03.1118, versionCode 1118 (see apk-after.txt)
- Server version:   Miniflux 2.2.6
- Server API check: GET /v1/entries -> status and changed_at of the four articles
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/15-or-below-steps/capy-983 (read 2026-12-23)

## Symptom on the server (one sentence)
When an article that is already read is opened again, the app sends 'read' once more, Miniflux switches the article back, and it is unread on the server.

## Steps in the app (after connecting)
1. Open the first article, Parity A.
2. Swipe to Parity B.
3. Swipe to Parity C.
4. Swipe back to Parity B. This is where the bug acts first.
5. Swipe to Parity C again.
6. Swipe to Parity D.
7. Go back to the list and refresh.

## Neutral goal (the task without the symptom)
Sign in to the Miniflux server {server} as the user '{username}' with the password <<password>>. Its feed 'Parity Feed' with the four unread articles Parity A, Parity B, Parity C and Parity D is there already. Then open the article Parity A, go on to B and C, back to B, and forward to C and D, go back to the list and refresh it.

## Expected difference
Website stores: all four articles read
App (before fix) stores: Parity B and Parity C unread

## Needs
A Miniflux server with the account tester, its Google Reader API on, and the feed Parity Feed (category Parity) with the unread articles Parity A to D.
