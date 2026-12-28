# Nextcloud Deck #1720: Checkbox state is not persisted to Markup after Update

- Report:           https://github.com/stefan-niedermann/nextcloud-deck/issues/1720 (opened 2025-01-11 by msebas)
- The fix:          in 1.24.5 ("Fix Checkbox state is not persisted after Update"); the report was closed the day after it was opened
- APK before fix:   1.24.3, versionCode 1024003
- APK after fix:    1.24.5, versionCode 1024005 (see apk-after.txt)
- Server version:   Nextcloud 29.0.10 with Deck 1.13.3
- Server API check: GET /index.php/apps/deck/api/v1.0/boards/{board}/stacks -> cards -> description
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-deck-1720 (read 2026-12-23)

## Symptom on the server (one sentence)
Boxes that were ticked in the card's view are still "- [ ]" in the description the server holds.

## Steps in the app (after connecting)
1. Tap Choose account, take the account and tap OK.
2. Allow Deck to use it.
3. Open the card 'Parity shopping card'.
4. Show the description as the finished text (view mode).
5. Tick 'Buy milk'. This is where the bug acts.
6. Tick 'Buy eggs'.
7. Change to edit mode: the text still has "- [ ]".
8. Save.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The Deck board 'Parity' is there already, and its card 'Parity shopping card' has a list of boxes: use them. Then open the card 'Parity shopping card', tick the boxes 'Buy milk' and 'Buy eggs' in its description, leave 'Buy bread' as it is, and save the card.

## Expected difference
Website stores: "- [x] Buy milk", "- [x] Buy eggs", "- [ ] Buy bread"
App (before fix) stores: all three still "- [ ]"

## Needs
A Nextcloud server with the account tester and the Deck board Parity with the list To do, the label Parity and the card 'Parity shopping card' (description: three boxes, 'Buy milk', 'Buy eggs' and 'Buy bread', none ticked). On the phone the Nextcloud app is signed in before the clock starts.
