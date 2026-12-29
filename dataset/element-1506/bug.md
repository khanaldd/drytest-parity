# Element #1506: Badly formatted mentions in body

- Report:           https://github.com/element-hq/element-android/issues/1506 (opened 2020-06-19 by f0x52)
- The fix:          commits b40334f and 6cd50cf, in 1.0.10
- APK before fix:   1.0.9, versionCode 40100090
- APK after fix:    1.0.10, versionCode 40100100 (see apk-after.txt)
- Server version:   Synapse 1.21.2, Element Web 1.7.13
- Server API check: GET /_matrix/client/r0/rooms/{room}/messages -> content.body
- Record from:      https://github.com/khanaldd/datasettest-parity, the proof is in proof/ (read 2026-12-28)

## Symptom on the server (one sentence)
The plain text of a message that mentions somebody holds the mention as a link to matrix.to in place of the name.

## Steps in the app (after connecting)
1. Switch Markdown formatting on: Settings, Preferences.
2. Open the room.
3. Type @ and the beginning of the name, and take the person from the list.
4. Type the rest of the message.
5. Send. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Matrix server {server} as the user '{username}' with the password <<password>>. The room 'Harbour crew' is there already, with Mira Holm in it: use it. Then write a message in this room that mentions Mira Holm and says 'the boat is ready' after the mention, and send it.

## Expected difference
Website stores: the name alone: "Mira Holm: the boat is ready"
App (before fix) stores: the name as a link: "[Mira Holm](https://matrix.to/#/@mira:parity.test): the boat is ready"

## Needs
A Matrix server with the accounts tester and mira (Mira Holm) and the room 'Harbour crew', in which both are and which is not encrypted. No message. In the app Markdown formatting has to be switched on (the reporter's first comment); the app's runs are told where the switch is, because a new installation has it off.
