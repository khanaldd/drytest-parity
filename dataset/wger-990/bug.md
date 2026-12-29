# wger #990: Copying previous set entry that has no RIR changes RIR to zero

- Report:           https://github.com/wger-project/flutter/issues/990 (opened 2025-11-17)
- The fix:          https://github.com/wger-project/flutter/pull/989, in 1.9.2
- APK before fix:   1.9.1, versionCode 110 (the version of the report)
- APK after fix:    1.9.2 (see apk-after.txt)
- Server version:   wger 2.4.0-alpha2 (commit f5f145037a02d1bb765355b072496d7d82eada02)
- Server API check: GET /api/v2/workoutlog/ -> rir
- Record from:      https://github.com/khanaldd/datasettest-parity, case wger-990 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
A set that is copied from an earlier one without RiR is stored with RiR 0 instead of none.

## Steps in the app
1. Press "Use custom server", type the user name, the password and the address http://10.0.2.2:17760 and press Log in.
2. Press "Go to detail page" of the routine Strength.
3. Press the day Full body, then Start.
4. Go on with the arrow at the bottom right (no label) to the set of Bench Press.
5. Press the earlier set (8 x 40 kg with its date) in the list of past sets: it fills the new entry.
6. Press Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the wger server {server} as the user '{username}' with the password <<password>>. The routine 'Strength' with the day 'Full body' is there already; its exercise, Bench Press, was trained yesterday with one set of 8 repetitions and 40 kg, for which no RiR was given. Then log today's workout of that day: take over yesterday's set without a change and save it.

## Expected difference
Website stores: the new set without RiR (null)
App (before fix) stores: the new set with RiR 0

## Needs
An earlier set without RiR: the report copies one. The proof's: one day, one exercise, one set of yesterday. The report's server is 2.4.0a2; wger/server:2.4 refuses app 1.9.1,
so the server is built from the source of the proof's commit.
