# Validation: element-1506

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51770557788
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| arm | after |
|---|---|
| app with the bug | `[name](https://matrix.to/#/@name:server): ...` |
| fixed app, website | `name: ...` |

Evidence: proof/verdict.json and proof/validation.md.

## Checked here on 2026-12-28
- The APK with the bug has the size of the proof's file; its checksum, package, version and target SDK are in apk-before.txt.
- The server starts from nothing, is reset and starts again; the room is empty then, and the website's sign-in works.
- The rule on the live server: no at the start; no after a message with the plain name was sent over the API; yes after one with the link in its plain text.
- A script signed in to the website, mentioned Mira Holm and sent the message: the plain text holds the name alone.

## Not checked here
- The app was not started here, and no agent has run on the app or the website.
- The bug needs Markdown formatting switched on, which is off in a new installation. The app's runs are told so in signin_app; the report itself does not say it, only a comment of the reporter.
- This Synapse has no way to lift the message limit for one user. No limit was hit in the few messages sent here.
