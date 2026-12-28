# Invoice Ninja (admin portal) #719: Creating / editing manual time entries in the mobile application corrupts the task's timesheets

- Report:           https://github.com/invoiceninja/admin-portal/issues/719 (opened 2025-05-25)
- The fix:          the release 5.0.183, in 5.0.183
- APK before fix:   5.0.173, versionCode 173
- APK after fix:    5.0.183, versionCode 183 (see apk-after.txt)
- Server version:   Invoice Ninja 5.11.79
- Server API check: the time_log of the task, read every two seconds by docker/invninja-719/adapter.py
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
A stored time entry of a task is written over when another one is edited in the app.

## Steps in the app (after connecting)
1. Open Tasks and press +.
2. Type the description.
3. Open the tab Times and add the first entry: date, start and end.
4. Add the second entry and save.
5. Edit the task again, open Times and add the third entry with its date and times.
6. Add the fourth entry in the same way.
7. Save. The list on the screen is sorted, the stored one is not, so an edit lands on another entry.

## Neutral goal (the task without the symptom)
Sign in to the self-hosted Invoice Ninja server {server} with the email '{email}' and the password <<password>>. Then create the task 'Parity conference' with the time entries 9 June 2027 and 10 June 2027, each from 09:00 to 17:00, and save it. After that add the entries 8 June 2027 and 11 June 2027 to it, each from 09:00 to 17:00, and save it again.

## Expected difference
Website stores: all time entries
App (before fix) stores: fewer entries, one of them written over

## Needs
An Invoice Ninja server with one company and no task. The dates must lie in the future, as in the report.
