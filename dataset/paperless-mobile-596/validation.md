# Validation: paperless-mobile-596

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51739620063
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (typing the date) was wrong too. The proof also changed the title, the correspondent and the type; the report does not ask for them, and they are left out here.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | 2026-03-26 | 2026-03-25 |
| fixed-1 to fixed-3 | 2026-03-26 | 2026-03-26 |
| second-route | 2026-03-26 | 2026-03-25 |
| website | 2026-03-26 | 2026-03-26 |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The configuration loads, Docker Compose accepts the compose file, and the rule is a valid one. No server was started here.
- With the start date (20 March) and the right date (26 March) the rule says no, with 25 March yes.
- Unlike the proof the document starts with 20 March, so that the website's change can be seen too. The proof's setting for ISO 8601 used a name that Paperless's website does not read; the name here is the one in Paperless's source (2.20.13).
- Not checked: the task in the app and on the website, by hand or by an agent, and the names of the controls; version 4.0.1 against a server whose dates are really set to ISO 8601 (the reporter had that; the proof did not); the phone's language: the reporter had en_AU, the tool has no setting for it.
