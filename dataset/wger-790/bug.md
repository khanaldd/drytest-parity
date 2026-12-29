# wger #790: Workout Session - start/end time are invalid

- Report:           https://github.com/wger-project/flutter/issues/790 (opened 2025-04-16)
- The fix:          https://github.com/wger-project/flutter/pull/794, in 1.8.2
- APK before fix:   1.8.1, versionCode 60 (the version of the report)
- APK after fix:    1.8.2 (see apk-after.txt)
- Server version:   wger 2.3
- Server API check: GET /api/v2/workoutsession/ -> time_start and time_end
- Record from:      https://github.com/khanaldd/datasettest-parity, case wger-790 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The workout session is stored with the start time 00:00 and the end time 00:00.

## Steps in the app
1. Press "Use custom server", type the user name, the password and the address http://10.0.2.2:16010 and press Log in.
2. Press "Go to detail page" of the routine Strength.
3. Press the day Full body, then Start.
4. Go on with the arrow at the bottom right (no label) to the first set.
5. Type the repetitions and the weight and press Save.
6. Go on over the pause to the next set and log it; the same for the two sets of the second exercise.
7. Go on to the page Workout session at the end.
8. Press Save. This is where the bug acts: the page offers 00:00 as start and as end.

## Neutral goal (the task without the symptom)
Sign in to the wger server {server} as the user '{username}' with the password <<password>>. The routine 'Strength' with the day 'Full body' is there already; the day has two sets of Bench Press and two sets of Squats. Then do the workout of that day: log its sets, and at the end save the workout session with its start and end time.

## Expected difference
Website stores: the session with the start and the end time that were entered
App (before fix) stores: the session from 00:00:00 to 00:00:00

## Needs
A routine that runs today, with one day of two exercises with two sets each (the proof's routine). No workout session: wger makes one without times
with the first set that is logged, and that is the state the app mishandles. wger 2.4 refuses app 1.8.1 ("Update needed"), and there is no image of 2.3;
docker/wger-790/Dockerfile builds it from the source of the tag 2.3, as the proof did.
