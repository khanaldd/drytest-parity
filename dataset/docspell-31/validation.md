# Validation: docspell-31

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51754209832
- With the app with the bug the document had a name made from the phone's number in 3 of 3 runs and on a second way; with the
  fixed app (3 of 3) and the website it had the file's name.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK, size and checksum are those of the proof.
- Only files: config, recipe and rule load, the compose file is valid, its images are pinned and found at their registry, and
  its ports are on 127.0.0.1.
- Rule, on made-up data: no for 'no document, or still being worked on', 'right', 'right, with ending'; yes for 'a number',
  'a prefix'.
- The app's source at 0.4.0 sends the last part of the file's address as name.
- The table and the column that the recipe changes to fix the upload address were read in the source of 0.34.0.

## Not checked here
- The server was never started, no page of the website was opened and the app was not run.
- Whether an upload to the fixed address phone-upload is accepted.
- How long joex works on the file: the run waits up to 420 seconds for it.

## Not runnable yet: what the tool lacks for the app
1. Docspell Share cannot pick a file itself: a share always starts in another app. The Files app and the share sheet may be in front (the site has `files`), but the agent has no action to open the Files app or to leave the tested app.
2. `src/parity/prompts.py` tells the agent to stay in this application.
