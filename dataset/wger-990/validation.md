# Validation: wger-990

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51800894283
- The copied set was stored with RiR 0 in 3 of 3 runs of the app with the bug and on a second way, and without RiR by the fixed app and on
  the website.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28, without starting anything
- The APK with the bug: package, version code, target SDK, size and SHA-256 (apk-before.txt); the size is the one of the proof.
- The server image: the base images are named by their digests; the commit is the one of the proof.
- The tool reads the configuration, the start state's script and the rule; compose.yml is valid.
- Rule, on made-up answers in the shape of the probe's: yes for the wrong data of the proof, no for the right data, the start and half way.
- The source of the app 1.9.1: the earlier set's missing RiR is read as 0, and pressing that set copies it into the new entry. A new set that is
  saved without copying keeps no RiR.

## Not checked here
- No server, no emulator and no run of the app or the website: only the files were written and checked.
- The image has not been built. Its steps are the proof's, with SQLite and without celery and redis, as in wger-576.
- The proof made the routine after the sign-in and started the app again, because a routine made before did not appear. The cause it
  found, nginx passing on the address without its port, is put right in nginx.conf here; that this is enough was not tried.
