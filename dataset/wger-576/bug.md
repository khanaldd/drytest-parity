# wger #576: incorrect timezone handling for ingredient logs, causes consumed items to show up for yesterday instead of today

- Report:           https://github.com/wger-project/flutter/issues/576 (opened 2024-05-08)
- The fix:          https://github.com/wger-project/flutter/pull/891, in 1.9.0
- APK before fix:   1.8.4, versionCode 90 (the last release before the fix)
- APK after fix:    1.9.0 (see apk-after.txt)
- Server version:   wger 2.4.0-alpha1 (commit fc05154c of 2025-09-11)
- Server API check: GET /parity/diary/ -> hours_off (docker/wger-576/parity_diary.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, case wger-576 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The diary entry is stored at another moment than the one that was logged: the server reads the phone's clock time as its own, six hours early for a phone in New York and a server in Berlin.

## Steps in the app
1. Press "Use custom server", type the user name, the password and the address http://10.0.2.2:16030 and press Log in.
2. Press the tab Nutrition.
3. Press the plus (no label) at the bottom right and type a description.
4. Press Save: the new plan opens.
5. Press the button Log ingredient to nutrition diary.
6. Type a part of the name into the search field and choose Rolled Oats.
7. Type 100 into the weight; leave date and time as they are.
8. Press Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the wger server {server} as the user '{username}' with the password <<password>>. The account has no nutrition plan yet; the only ingredient of this server is 'Rolled Oats'. Then make a nutrition plan and log 100 g of 'Rolled Oats' to its diary for today at the present time.

## Expected difference
Website stores: the moment that was logged (hours_off 0)
App (before fix) stores: a moment six hours earlier (hours_off -6)

## Needs
The phone and the server in different time zones: the phone in New York ([android] timezone), the server in Berlin, as in the proof. With both in the same zone
the version with the bug stores the right moment. The reporter saw an older version that logged every entry at midnight; what is left of the report in 1.8.4 is
the wrong zone. One ingredient, because a fresh wger has none and a user cannot add one. The server is built from source as in the proof:
2.4 refuses app 1.8.4 and wger/server has no image between 2.3-dev and 2.4.
