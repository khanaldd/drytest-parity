# Validation: nextcloud-notes-1104

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51763154390
- The app with the bug stored the note without the dash in 3 of 3 runs, the fixed app (3 of 3) and the website with it.
  Editing a note that had the dash took it out too.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK, size and checksum are those of the proof.
- Only files: config, recipe and rule load, the compose file is valid, its images are pinned and found at their registry, and
  its ports are on 127.0.0.1.
- Rule, on made-up data: no for 'no note', 'right', 'half way: still 'New note'', 'half way: only the date typed', 'half way:
  date and dash', 'a title that never had a dash'; yes for 'as in the proof', 'with the run's code'.
- The Nextcloud app 3.10.1, which signs the phone in, is the file that nextcloud-deck-204 uses (same checksum).

## Not checked here
- The server was never started, no page of the website was opened and the app was not run.
- Whether Nextcloud 3.10.1 signs in and hands the account to Notes 3.2.2 here (the proof used the same pair of server and
  app).
- Whether the tool's own preparation of the Nextcloud app works with this version: nextcloud-deck-204 has the same setting.
