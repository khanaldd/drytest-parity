# Validation: tremotesf-53

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51275826351
- The app with the bug stored 111 for both directions in 3 of 3 runs, also when the upload limit was typed first; the fixed app and
  the website stored 111 and 222.

Evidence: proof/verdict.json.

## Checked here on 2026-12-28, without starting anything
- The APK with the bug: package, version code, target SDK, size and SHA-256 (apk-before.txt); the size is the one of the proof.
- The server image: its digest was read from the registry; it holds the image the proof ran on.
- The tool reads the configuration, the start state's script and the rule; compose.yml is valid.
- Rule, on made-up answers in the shape of the probe's: yes for the wrong data of the proof, no for the right data, the start and half way.

## Not checked here
- No server, no emulator and no run of the app or the website: only the files were written and checked.
- This APK was built for Android 11 and does not name the permission for notifications, so none is given to it before the run. Android
  may ask about notifications at the first start.
