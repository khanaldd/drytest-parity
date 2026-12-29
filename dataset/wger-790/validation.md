# Validation: wger-790

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51735681587
- The app with the bug stored the session from 00:00 to 00:00 in 3 of 3 runs and on a second way, the fixed app and the website
  other times. The proof put a session of today without times on the server first.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK and size are those of the proof.
- The server (built from the source of the tag 2.3; it calls itself 2.4.0a1 and asks for app 1.8.0 or later) started, was reset
  once and started again. The probes answer with the token.
- Rule, on data stored over the API: no on the empty start, no after the first logged set (wger then makes the session itself,
  without times), yes with 00:00 to 00:00, no with 13:05 to 13:45.
- Website by hand: signed in, opened the log page of the day, sent the session form and the four sets; both were stored.
- The website of this version reckons in Europe/Berlin whatever the zone of the browser is: with a browser in New York 1:05 PM
  was stored as 07:05. The rule does not look at it.

## Not checked here
- No run of the app. Here no session is on the server at the start, other than in the proof: that the app offers 00:00 after
  the first logged set was only read in its source.
