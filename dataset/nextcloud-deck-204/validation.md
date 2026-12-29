# Validation: nextcloud-deck-204

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51754853943
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| arm | after |
|---|---|
| app with the bug | the due time 12:00 after the move |
| fixed app, website | the due time 09:30 after the move |

Evidence: proof/verdict.json and proof/validation.md.

## Checked here on 2026-12-28
- The APK with the bug has the size of the proof's file; its checksum, package, version and target SDK are in apk-before.txt.
- The server started once from nothing. That first start ended with an error in the recipe while Deck was being installed; Deck 0.8.2 was there afterwards and a second start went through. Which step failed is not known. The recipe now judges the installation by the list of apps and not by the exit code of app:enable; this change has not run on a server.
- Without a server: the config loads, the rule parses, the recipe and the adapter load.
- The adapter and the rule on made-up answers of Deck: no when empty, without a due date, half way, after a move that kept 09:30, and after a move with 12:00 set by the user; yes after a move that turned 09:30 into 12:00.

## Not checked here
- The app was not started here, and no agent has run on the app or the website.
- The tool cannot do the move in the app: version 0.0.12 moves a card only by holding it and drawing it to the edge of the screen, and the driver has no such action. The menu of a card has no entry for it (read in the source).
- The rule on the live server, the probes with the token, the website's sign-in, and moving a card on the website, which is a drag there too.
- A move within two seconds after the due time was saved can be missed by the adapter: it then sees both at once and takes the older time as the one before the move.
- Whether the Nextcloud app 3.10.1 takes the tool's sign-in link: the manifest has the activity for it; it was not started.
