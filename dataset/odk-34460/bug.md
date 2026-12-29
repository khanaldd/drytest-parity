# ODK Collect forum 34460: Triggers not working on Groups on ODK Collect

- Report:           https://forum.getodk.org/t/triggers-not-working-on-groups-on-odk-collect/34460 (opened 2021-07-26 by EvansO)
- The fix:          JavaRosa #671 (Allow fields in group to trigger action outside), in ODK Collect 2022.3.0
- APK before fix:   v2022.2.3, versionCode 4444
- APK after fix:    v2022.3.0, versionCode 4477 (see apk-after.txt)
- Server version:   ODK Central 2024.2.0 (the proof used 1.5.4)
- Server API check: GET /v1/projects/1/forms/odk34460/submissions/<id>.xml -> the eight ratings of group2
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/odk-34460; a copy is in proof/

## Symptom on the server (one sentence)
The form reaches the server with 0 beneficiaries observed and without the eight ratings, which the form sets to "no information" for that number.

## Steps in the app (after connecting)
1. Open the form Distribution Monitoring 34460.
2. Fill in the first page, with 0 beneficiaries observed.
3. Go to the page Ratings. The ratings are empty. This is where the bug acts.
4. Go on to the end, save the form and send it.

## Neutral goal (the task without the symptom)
Sign in to ODK Central at {server} with the email address '{username}' and the password <<password>>. Then fill in the form 'Distribution Monitoring 34460' of the project 'Parity': visit type Monitoring, site type Distribution point, 3 staff present, 0 beneficiaries observed, waiting duration Under 30 minutes, complaint mechanism Yes. Choose nothing yourself on the page Ratings, and send the form.

## Expected difference
Website stores: "no_info" for each of the eight ratings
App (before fix) stores: nothing for each of the eight ratings

## Needs
ODK Central with the account tester@example.test, the project 'Parity', the form of docker/odk-34460/form.xml and an access for the app. No form has been sent. The form is the proof's own form, which it modelled on the reporter's; it was an Excel sheet there and is written out here as the XForm that such a sheet becomes, because these servers have no converter.
