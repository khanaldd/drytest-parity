# Validation: nextcloud-talk-5420

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51762453320
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| arm | after |
|---|---|
| app with the bug | the name as plain text, no mention |
| fixed app, website | a mention of the person |

Evidence: proof/verdict.json and proof/validation.md.

## Checked here on 2026-12-28
- The APK with the bug has the size of the proof's file; its checksum, package, version and target SDK are in apk-before.txt.
- Only without a server: the config loads, the rule parses, the recipe and the adapter load.
- The adapter and the rule on made-up answers in the form the proof recorded: no when empty, after a conversation was made, with the mention kept, and for a message of Mira; yes for her name or user id as plain text.

## Not checked here
- The app was not started here, and no agent has run on the app or the website.
- The server was never started: neither the image, the download of Talk 22.0.2, the recipe, the probes nor the website's sign-in have been tried.
- The version of Talk on the proof's server is not recorded; 22.0.2 is our choice.
- A message that names Mira without any attempt to mention her counts as the bug too.
