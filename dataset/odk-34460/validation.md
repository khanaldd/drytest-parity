# Validation: odk-34460

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51750194127
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (the form saved as a draft and opened again) was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | nothing sent | 0 beneficiaries, eight ratings empty |
| fixed-1 to fixed-3 | nothing sent | 0 beneficiaries, eight times no_info |
| second-route | nothing sent | eight ratings empty |
| website | nothing sent | eight times no_info |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The server is ODK Central 2024.2.0 with Enketo 7.4.0, not the proof's 1.5.4: the bug is in the app. The app has not been tried against this version here (collect-3033 uses the same servers).
- The form is written by hand after the proof's Excel sheet. Central takes it, lists it for the app and gives it out with its eight setvalue parts.
- The server starts from nothing, after a reset too. The first tries showed two faults, both removed: the form was published before Enketo was there and could not be opened on the website, and Enketo ended when the proxy restarted.
- In a scripted browser the tester signed in and the form was filled in with 0 beneficiaries: Enketo set the eight ratings to No information by itself, the form was sent, and the rule says no.
- Over the app's own address: the start, 0 beneficiaries with eight no_info, and 4 beneficiaries without ratings: no. 0 beneficiaries without ratings: yes.
- The report's own words speak of a trigger on groups in general; this form is the one the proof made after it.
