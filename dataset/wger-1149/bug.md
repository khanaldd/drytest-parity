# wger #1149: Cannot save exercise when added outside of the routine

- Report:           https://github.com/wger-project/flutter/issues/1149 (opened 2026-03-17)
- The fix:          https://github.com/wger-project/flutter/pull/1175, in 1.11.0
- APK before fix:   1.10.2, versionCode 190 (the version of the report)
- APK after fix:    1.11.0 (see apk-after.txt)
- Server version:   wger 2.4
- Server API check: GET /api/v2/workoutlog/ and GET /parity/refused/ -> the sets stored and the sets refused (docker/wger-1149/parity_refused.py)
- Record from:      our own search of closed GitHub issues, 2026-12-24

## Symptom on the server (one sentence)
A set of an exercise that was added during the workout is sent without its units; the server refuses it and nothing is stored.

## Steps in the app
1. Press "Use custom server", type the user name, the password and the address http://10.0.2.2:12840 and press Login.
2. Press "Go to detail page" of the routine Strength.
3. Press the day Full body: the workout starts.
4. Open the menu at the top right (no label) and its second tab.
5. Press the plus (no label) under Bench Press.
6. Type a name into "Search exercise to add" and choose an exercise from the list.
7. Press the arrow (no label) beside the added exercise.
8. Type the repetitions and the weight.
9. Press Save. This is where the bug acts: the app shows an error.

## Neutral goal (the task without the symptom)
Sign in to the wger server {server} as the user '{username}' with the password <<password>>. The routine 'Strength' with the day 'Full body' and the exercise 'Bench Press' is there already. Then start the workout of that day, add another exercise to it and log one set of the added exercise with 10 repetitions and 20 kg.

## Expected difference
Website stores: a workout log of the added exercise
App (before fix) stores: no workout log; the server refused it

## Needs
The report was made with 2.5.0a1, which has no image. 2.4 is the last release before it and has the same check of the units; the
released 2.5 lets this version of the app no longer sign in. A refused set leaves nothing in wger's data, so a small
add-on of the test server notes refused sets. It changes no answer.
