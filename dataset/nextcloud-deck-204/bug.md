# Nextcloud Deck #204: moving a card to another list changes its due time

- Report:           https://github.com/stefan-niedermann/nextcloud-deck/issues/204
- The fix:          in 0.0.15, as the crawl's proof records it
- APK before fix:   0.0.12, versionCode 12
- APK after fix:    0.0.15, versionCode 15 (see apk-after.txt)
- Server version:   Nextcloud 17.0.10, Deck 0.8.2
- Server API check: GET /index.php/apps/deck/api/v1.0/boards/{board}/stacks -> cards[].duedate
- Record from:      https://github.com/khanaldd/datasettest-parity, the proof is in proof/ (read 2026-12-28)

## Symptom on the server (one sentence)
After the card was moved to another list the server holds another due time than before the move.

## Steps in the app (after connecting)
1. Open the board 'Parity'.
2. Make a card in the list 'To do' and save it.
3. Open the card again and set a due date and time.
4. Save it.
5. Hold the card, draw it to the edge of the screen and let it go in the list 'Doing'. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The Deck board 'Parity' is there already, with the lists 'To do' and 'Doing', which are empty: use it. Then make a card in the list 'To do', save it, open it again and give it a due date in the next days at 9:30, save it, and move the card to the list 'Doing'.

## Expected difference
Website stores: the due time that was set (09:30)
App (before fix) stores: 12:00 of the same day (09:30 with its hours and minutes lost)

## Needs
A Nextcloud with the Deck app, the account tester and the board 'Parity' with the empty lists 'To do' and 'Doing'. No card. On the phone the Nextcloud app, signed in to the account; the phone's zone is UTC.
