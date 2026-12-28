# Validation: nextcloud-deck-1720

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51478823057
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no box ticked | no box ticked |
| fixed-1 to fixed-3 | no box ticked | milk and eggs ticked |
| second-route (eggs first) | no box ticked | no box ticked |
| website | no box ticked | milk and eggs ticked |

Evidence: verdict.json in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- By hand on the emulator (Android 17), with the test's own tool: 'Buy milk' was ticked in the finished text and the card saved. The server's text still had three times "- [ ]". Changing to edit mode after three ticks shows "- [ ]" too, as in the report's second picture.
- When the finished text is first shown, only its last line, 'Buy bread', is in view and without its box; after a tap on it all three lines are there with their boxes. The crawl's run shows the same: its first tap, meant for 'Buy milk', ticked 'Buy bread'. The app does this, not the bug's fix.
- The boxes are parts of one text, which Android's layout does not list as controls. Since 2026-12-23 the test's helper on the phone lists such parts for every app.
- About ten steps here, choosing the account included. The crawl's 11 steps also set a date and a label, which the report does not ask for.
