# Validation: invoiceninja-663

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51725399245
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way was wrong too. The proof also gave the expense a vendor and a category; the report does not ask for them, and they are left out here.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no expense | payment type Cash |
| fixed-1 to fixed-3 | no expense | payment type empty |
| second-route | no expense | payment type Cash |
| website | no expense | payment type empty |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The configuration loads, Docker Compose accepts the compose file, and the rule is a valid one. No server was started here.
- At the start the rule says no. An expense without a payment type: no; one that is still marked as paid (it has a payment date): no; one with a payment type and no payment date: yes. Tested with made-up answers in the shape that Invoice Ninja's source gives them (ExpenseTransformer, 5.10.4).
- The app's source for this build shows that the switch sets and clears only the payment date.
- Not checked: the task in the app and on the website, by hand or by an agent, and the names of the controls; the first start of the server with this set of images on this computer; the dialog after the first sign-in (the proof saw 'Welcome to Invoice Ninja' with CLOSE).
