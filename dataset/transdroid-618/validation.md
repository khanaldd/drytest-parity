# Validation: transdroid-618

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51375615422
- A click on the link stored ParityMagnetName618 in 3 of 3 runs of the app with the bug, and Parity Magnet Name 618 with the fixed app and
  on the website.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28, without starting anything
- The APK with the bug: package, version code, target SDK, size and SHA-256 (apk-before.txt); the size is the one of the proof.
- The server image: its digest was read from the registry; the proof names the version only.
- The tool reads the configuration, the start state's script and the rule; compose.yml is valid.
- Rule, on made-up answers in the shape of the probe's: yes for the wrong data of the proof, no for the right data, the start and half way.
- The code of the APK (its classes.dex, read as text): the dialog From URL and a clicked link both hand the link to the same step, which decodes
  it and takes every space out (AddByMagnetUrlTask.getUrl) before it goes to qBittorrent.

## Not checked here
- No server, no emulator and no run of the app or the website: only the files were written and checked.
- The way through the app's own dialog, live. The proof's try of it does not count: its script cut the link off at the sign &, and the torrent
  had only its hash as a name. If the tool typed the link that way too, the rule would say no.
