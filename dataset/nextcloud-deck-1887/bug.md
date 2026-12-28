# Nextcloud Deck #1887: Editing a colored card clears its color with Deck server 1.18.2

- Report:           https://github.com/stefan-niedermann/nextcloud-deck/issues/1887 (opened 2026-07-03 by truAlexeyRu)
- The fix:          announced for 1.25.0; 1.25.3 is the first version of that line in F-Droid
- APK before fix:   1.24.8, versionCode 1024008
- APK after fix:    1.25.3, versionCode 1025003 (see apk-after.txt)
- Server version:   Nextcloud 34.0.1 with Deck 1.18.2
- Server API check: GET /index.php/apps/deck/api/v1.0/boards/{board}/stacks -> cards -> color
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-deck-1887 (read 2026-12-23)

## Symptom on the server (one sentence)
A card whose colour was set on the website has no colour any more after any other field of it was changed in the app.

## Steps in the app (after connecting)
1. Tap Choose account, take the account and tap OK.
2. Allow Deck to use it.
3. Open the card 'Parity colour card'.
4. Change its title.
5. Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The Deck board 'Parity' is there already, and its card 'Parity colour card' has a colour: use them. Then change the title of the card 'Parity colour card' to 'Parity colour card updated' and save it.

## Expected difference
Website stores: the changed title and the colour FF5733
App (before fix) stores: the changed title and no colour

## Needs
A Nextcloud server with the account tester and the Deck board Parity with the list To do, the label Parity and the card 'Parity colour card' (description 'Seeded card', colour FF5733). On the phone the Nextcloud app is signed in before the clock starts.
