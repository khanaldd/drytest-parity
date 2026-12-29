# Validation: tremotesf-294

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51316967447
- After Start now the torrent waited in the queue in 3 of 3 runs of the app with the bug; the fixed app and the website started
  it.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28, without starting anything
- The APK with the bug: package, version code, target SDK, size and SHA-256 (apk-before.txt); the size is the one of the proof.
- The server image: its digest was read from the registry; it holds the image the proof ran on.
- The tool reads the configuration, the start state's script and the rule; compose.yml is valid.
- Rule, on made-up answers in the shape of the probe's: yes for the wrong data of the proof, no for the right data, the start and half way.

## Not checked here
- No server, no emulator and no run of the app or the website: only the files were written and checked.
- NOT READY: the website part cannot be done with the tool as it is. Transmission 4.0.5 has "Resume now" only in the menu of the right
  mouse button (its source at that version, and the proof's screenshot), and the web driver has no right click: its long press is a
  long left click (src/parity/drivers/web.py).
- In the proof, taps on the row Start now of the app's menu did not register, and the script had to use the keyboard.
