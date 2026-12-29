# wger #1084: Workout log not logging on correct date

- Report:           https://github.com/wger-project/flutter/issues/1084 (opened 2026-01-18)
- The fix:          https://github.com/wger-project/flutter/commit/1d2bcc62dda2b9508c05e420cbf6e4879b547b44, in 1.10.1
- APK before fix:   1.10.0, versionCode 170 (the version of the report)
- APK after fix:    1.10.1 (see apk-after.txt)
- Server version:   wger 2.4
- Server API check: GET /api/v2/workoutlog/ -> date
- Record from:      https://github.com/khanaldd/datasettest-parity, case wger-1084 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
A set that was filled in from an earlier set is stored with the earlier set's date and time, so it belongs to the earlier workout and today's has none.

## Steps in the app
1. Press "Use custom server", type the user name, the password and the address http://10.0.2.2:16020 and press Log in.
2. Press "Go to detail page" of the routine Strength.
3. Press the day Full body, then Start.
4. Go on with the arrow at the bottom right (no label) to the set of the first exercise.
5. Press the earlier set (8 x 40 kg with its date) in the list of past sets: it fills the new entry.
6. Change the repetitions to 9 and the weight to 42.
7. Press Save. This is where the bug acts.
8. Go on to the second exercise and do the same.
9. Go on to the end of the workout.

## Neutral goal (the task without the symptom)
Sign in to the wger server {server} as the user '{username}' with the password <<password>>. The routine 'Strength' with the day 'Full body' is there already; its two exercises, Bench Press and Squats, were trained three days ago with one set of 8 repetitions and 40 kg each. Then log today's workout of that day: for each of the two exercises take over the earlier set, change it to 9 repetitions and 42 kg and save it, and finish the workout.

## Expected difference
Website stores: the two sets with today's date
App (before fix) stores: the two sets with the date and time of the earlier sets, three days ago

## Needs
A routine that was trained on an earlier day: the report copies the sets of an earlier workout. The proof's routine: one day, two exercises, one set each,
trained three days ago. The earlier sets are from 07:31:17, a second no other set falls on, so that the rule can tell a set with the earlier date without knowing today's date.
The report's server is 2.4.0a3; 2.4 is the release of it, as in the proof.
