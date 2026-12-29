# Nextcloud Talk #5420: a mention is lost when the space after it is removed

- Report:           https://github.com/nextcloud/talk-android/issues/5420
- The fix:          in 22.0.3
- APK before fix:   22.0.2, versionCode 220000290
- APK after fix:    22.0.3 (see apk-after.txt)
- Server version:   Nextcloud 32.0.0, Talk 22.0.2
- Server API check: GET /ocs/v2.php/apps/spreed/api/v1/chat/{token}?lookIntoFuture=0 -> message and messageParameters
- Record from:      https://github.com/khanaldd/datasettest-parity, the proof is in proof/ (read 2026-12-28)

## Symptom on the server (one sentence)
The message that was sent holds the name of the person as plain text; it is no mention, and the person is not notified.

## Steps in the app (after connecting)
1. Make a conversation with Mira Holm and open it.
2. Type @ and the beginning of the name, and take the person from the list.
3. Remove the space after the mention.
4. Type a space again and the rest of the message.
5. Send. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. No conversation with another person is there yet: make one with Mira Holm (user 'mira') first. Then start a message in it with a mention of Mira Holm, remove the space after the mention, type a space again and then 'please check the timetable', and send the message.

## Expected difference
Website stores: a message with a mention of mira (messageParameters holds mention-user1)
App (before fix) stores: a message with her name as plain text and no mention

## Needs
A Nextcloud with the Talk app and the accounts tester and mira (Mira Holm). They have no conversation; making one is part of the task.
