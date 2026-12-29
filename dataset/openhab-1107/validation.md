# Validation: openhab-1107

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51758633652
- The app with the bug stored 72.0 °C in 3 of 3 runs, typed or with the arrows; the fixed app (3 of 3) and the website 22.22
  °C.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK, size and checksum are those of the proof.
- Only files: config, recipe and rule load, the compose file is valid, its images are pinned and found at their registry, and
  its ports are on 127.0.0.1.
- Rule, on made-up data: no for 'start', 'right', 'half way: 71 °F', 'kept in Fahrenheit', 'not set'; yes for 'as in the
  proof', 'another number'.
- The add-ons file is at the address in seed.py, with the size of the proof; its checksum is the one Maven Central names (the
  file was not fetched).

## Not checked here
- The server was never started, no page of the website was opened and the app was not run.
- The container that fetches the add-ons before the start is new; the proof fetched the file in a step of its own. The first
  start needs the time of that download.
- The app shows some pages before its settings at the first start; the proof got past them, the tool has not tried.
