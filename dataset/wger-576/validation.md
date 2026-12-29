# Validation: wger-576

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51753976266
- Phone in New York, server in Berlin: the app with the bug stored the entry 6 hours too early in 3 of 3 runs and on a second way,
  the fixed app and the website at the right moment.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK and size are those of the proof.
- The image of the server's program was built once from the pinned sources. The image of its web front was not built.
- Offline: the config loads, the rule parses, and on made-up data in the shape of the probe it says yes to 6 hours too early and
  no to the right moment, to an entry without a noted time and to the empty start.

## Not checked here
- The server was never started: not the account, not the probe /parity/diary/ (docker/wger-576/parity_diary.py), not the website.
- No run of the app.
