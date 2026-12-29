# Validation: tremotesf-292

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51267232257
- The app with the bug stored 222 for the download and left the upload at its start value in 3 of 3 runs; the fixed app and the
  website stored 111 and 222.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28, without starting anything
- The APK with the bug: package, version code, target SDK, size and SHA-256 (apk-before.txt); the size is the one of the proof.
- The server image: its digest was read from the registry; it holds the image the proof ran on.
- The tool reads the configuration, the start state's script and the rule; compose.yml is valid.
- Rule, on made-up answers in the shape of the probe's: yes for the wrong data of the proof, no for the right data, the start and half way.

## Not checked here
- No server, no emulator and no run of the app or the website: only the files were written and checked.
- Whether the app's switch for the alternative limits works in 2.10.2: the proof started with them on. The rule does not need it.
- If the upload limit is typed before the download limit, the download limit is right again at the end; the rule sees the step before.
