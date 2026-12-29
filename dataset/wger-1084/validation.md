# Validation: wger-1084

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51736335961
- The app with the bug stored the copied sets under the date of the earlier workout in 3 of 3 runs and on a second way, the fixed
  app and the website under today.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK and size are those of the proof.
- The server (wger 2.4, the image of the proof by its digest) started and was reset. The probes answer with the token.
- Rule, on sets stored over the API: no at the start, yes with the earlier set's date (sent with its zone and as UTC), no with
  the present date.
- Website by hand: signed in, opened the log page of the day and sent its two sets; both were stored under today. The page
  offers 8 x 40 kg by itself; it has no button that takes over an earlier set.

## Not checked here
- No run of the app. The proof's app runs also met a message "Couldn't connect to server" (OK) and error messages while the
  address was typed.
