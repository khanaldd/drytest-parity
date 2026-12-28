# Nextcloud Talk #4248: The selection of a personalized date on the calendar reminder for a message doesn't works correctly

- Report:           https://github.com/nextcloud/talk-android/issues/4248 (opened 2024-09-19)
- The fix:          https://github.com/nextcloud/talk-android/pull/4273 ("Fix wrong value when choosing custom reminder date", merged 2024-09-27), first in 20.0.3
- APK before fix:   20.0.1, versionCode 200000190
- APK after fix:    20.0.4 (see apk-after.txt)
- Server version:   Nextcloud 28.0.10 with Talk 18.0.11 (both as in the report)
- Server API check: GET /ocs/v2.php/apps/spreed/api/v1/chat/{token}/{messageId}/reminder -> timestamp
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-talk-4248 (read 2026-12-24)

## Symptom on the server (one sentence)
The reminder is stored for today's weekday in the chosen week, not for the chosen day.

## Steps in the app (after connecting)
1. Open the conversation "Harbour crew".
2. Write a message and send it.
3. Press the message long and choose "Remind me later".
4. Choose "Custom".
5. Choose a day that is another weekday than today, and confirm. This is where the bug acts: the app takes today's weekday in that week.
6. Choose the time and confirm.
7. Press "Set".

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then, in the conversation 'Harbour crew', write the message 'Berth plan {run_tag}' and set a reminder for it with a date and time of your own: a day of next week that is another weekday than today, at 16:45.

## Expected difference
Website stores: the chosen day and time
App (before fix) stores: today's weekday in the chosen week, at the chosen time

## Needs
A Nextcloud server with Talk, the account tester and the empty conversation 'Harbour crew'. The day of the test decides what is wrong: the chosen day must be another weekday than today.
