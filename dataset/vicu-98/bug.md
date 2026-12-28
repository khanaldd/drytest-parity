# Vicu #98: Date/time field: manual edit clears the time on done

- Report:           https://github.com/rendyhd/Vicu-Mobile/issues/98 (opened 2026-11-07 by sreich)
- The fix:          commit 'fixes for issues 97, 98 and 99', in 2.8.0 (the parser now reads a day word together with a date and a time)
- APK before fix:   2.7.0, versionCode 56
- APK after fix:    2.8.0, versionCode 57 (see apk-after.txt)
- Server version:   Vikunja 2.8.0
- Server API check: GET /api/v1/tasks -> due_date
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/vicu-98 (read 2026-12-23)

## Symptom on the server (one sentence)
After the time in the date and time field was changed by hand, the task's due date has no time any more: the server holds the end of that day (23:59:59).

## Steps in the app (after connecting)
1. Make a new task and give it a title.
2. Open When, choose Tomorrow, then Other time.
3. Set 1:00 PM and confirm.
4. Save the task.
5. Open the task again, then its When, then Pick a date.
6. In the field Date and time change 1:00 PM to 1:05 PM by hand.
7. Press Done. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Vikunja server {server} as the user '{username}' with the password <<password>>. Then make a task that is due tomorrow at 1:00 PM and save it. After that, open the task again, open its date picker and change the time to 1:05 PM by typing it into the date and time field, and save the task.

## Expected difference
Website stores: the due date with the time that was typed
App (before fix) stores: the same day at 23:59:59, which is how the app keeps a date without a time

## Needs
A Vikunja server with the account tester and its empty project Inbox. No task.
