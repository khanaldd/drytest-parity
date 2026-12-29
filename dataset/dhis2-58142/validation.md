# Validation: dhis2-58142

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51773898856
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no visit | the person, and no visit (the sync shows an error) |
| fixed-1 to fixed-3 | no visit | a completed visit with Parity Partner A |
| second-route | no visit | no visit |
| website | no visit | a visit with Parity Partner A |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The server was never started here: it needs about 3 GB. The computer had to be freed, so the server checks go on in GitHub Actions. Not checked live: the import of the program, the password that the recipe writes into the database, the sign-in, the proxy's record of what is sent, and the probe.
- The compose file is valid, and config and rule load. The adapter was run on made-up answers and a made-up record: nobody registered, the person alone, a visit with Partner A, and a visit first refused and then sent with Partner A: the rule says no. A visit sent without a partner, or with another combination than the two partners: yes.
- The form in which the app 2.9.1 sends the visit was not seen; the adapter reads both of DHIS2's tracker formats.
- The rule waits for the sync: a run that ends before 'Send' was tapped shows nothing.
