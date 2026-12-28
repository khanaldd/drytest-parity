# Element Android #1757: "<" in replies don't get quoted

- Report:           https://github.com/element-hq/element-android/issues/1757 (opened 2020-07-20 by freshprince)
- The fix:          https://github.com/element-hq/element-android/pull/4541 ("Fix reply and quote newlines", merged 2022-01-07), in 1.3.14
- APK before fix:   1.3.12, versionCode 40103124
- APK after fix:    1.3.14, versionCode 40103144 (see apk-after.txt)
- Server version:   Synapse 1.50.1 with Element Web 1.10.1
- Server API check: GET /_matrix/client/r0/rooms/<room>/messages -> content.formatted_body
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/element-1757 (read 2026-12-23)

## Symptom on the server (one sentence)
A reply with "<" in its text is stored with a raw "<" in the formatted message instead of "&lt;".

## Steps in the app (after connecting)
1. Open the room Parity Room.
2. Long-press the message of paritybot.
3. Choose Reply.
4. Type a text with "<" in it, such as: blubb blibli <3 testo
5. Send it. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Matrix server {server} as the user '{username}' with the password <<password>>. Then in the room 'Parity Room', reply to the message of paritybot with the text: blubb blibli <3 testo

## Expected difference
Website stores: the reply's formatted text ends in: blubb blibli &lt;3 testo
App (before fix) stores: the reply's formatted text ends in: blubb blibli <3 testo

## Needs
A Synapse server with the account tester and the made-up account paritybot, and the room 'Parity Room' (not encrypted) with both in it and one message of paritybot: testo pesto <3 blabla
