# DHIS2 Capture community 58142: Capture App (v2.9.1) not storing attribute option combination after event completion

- Report:           https://community.dhis2.org/t/58142 (opened 2024-04-15 by ACoetzer1988)
- The fix:          ANDROAPP-6160 (Attribute option combo is not saved in events), in 2.9.1.1
- APK before fix:   2.9.1, versionCode 129
- APK after fix:    2.9.1.1, versionCode 131 (see apk-after.txt)
- Server version:   DHIS2 2.40.3
- Server API check: GET /api/tracker/events -> attributeOptionCombo, and what the app sent
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/dhis2-58142; a copy is in proof/

## Symptom on the server (one sentence)
The person reaches the server and the completed visit does not: the app sends it without the implementing partner that was picked, and the server refuses it.

## Steps in the app (after connecting)
1. Fill in first name, last name, age and village, search, and choose Create new.
2. Accept the enrollment date and save the enrollment.
3. Add a new event and pick the implementing partner Parity Partner A.
4. Fill in the four questions of the visit and complete it. This is where the bug acts.
5. Synchronise the person and confirm with Send.

## Neutral goal (the task without the symptom)
Sign in to the DHIS2 server {server} as the user '{username}' with the password <<password>>. Then register a person in the program 'Parity Tracker 58142' of 'Parity Org Unit' (first name Amina, last name Case, age 34, village Kasese), add the event 'Parity Visit' with the implementing partner 'Parity Partner A' (visit reason Checkup, weight 70, temperature 37, visit notes None), complete the event, and in the app synchronise the data with the server.

## Expected difference
Website stores: the completed visit with Parity Partner A
App (before fix) stores: no visit (it was sent without a partner and refused)

## Needs
A DHIS2 server with the account tester, the organisation unit Parity Org Unit and the empty program Parity Tracker 58142, whose visits need one of two implementing partners. Nobody is registered.
