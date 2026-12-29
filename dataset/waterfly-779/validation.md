# Validation: waterfly-779

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51733728152
- The app with the bug stored the transaction about 66 minutes in the past in 3 of 3 runs and on a second way (UTC taken as Oslo's
  time, and some minutes for the form), the fixed app about 6 minutes, the website, with a browser in Oslo's zone, 1 minute.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK, size and checksum are those of the proof.
- The server started, was reset once and started again. The probes answer with the token, the website answers.
- Rule, on transactions stored over the API: no at the start, no with the present time in Oslo (1 minute), yes with the UTC time
  (61 minutes).
- Website by hand: signed in and opened the form for a withdrawal. A tour lies over the form at the first visit and has to be closed.

## Not checked here
- No transaction was saved on the website: the tour stopped the attempt.
- The website's form takes the clock of the browser and sends no zone (read in its source, CreateTransaction.vue). With the browser
  in New York the stored time would be 6 hours early, and in UTC (a GitHub runner) one hour early, which the rule takes for the
  bug. The browser has to run with TZ=Europe/Oslo.
- No run of the app.
