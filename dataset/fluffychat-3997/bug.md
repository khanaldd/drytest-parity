# FluffyChat #3997: a message forwarded out of a thread stays in the thread

- Report:           https://github.com/krille-chan/fluffychat/issues/3997 (opened 2026-11-16 by skillz-xx)
- The fix:          commit 14c361949e95cf7aa316528e04c671e5a5f7ba59, in 2.12.0
- APK before fix:   2.11.6, versionCode 3580
- APK after fix:    2.12.0 (see apk-after.txt)
- Server version:   Synapse 1.167.1, Element Web 1.12.38
- Server API check: GET /_matrix/client/v3/rooms/{room}/messages -> content.m.relates_to of the forwarded copy
- Record from:      https://github.com/khanaldd/datasettest-parity, the proof is in proof/ (read 2026-12-28)

## Symptom on the server (one sentence)
The copy that was forwarded to the room carries the thread's relation (rel_type m.thread), so it is part of the thread and not of the room's main timeline.

## Steps in the app (after connecting)
1. Open the room.
2. Open its thread.
3. Hold the message in the thread and choose Forward.
4. Choose the same room.
5. Send and confirm. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Matrix server {server} as the user '{username}' with the password <<password>>. The room 'Harbour crew' is there already, with a message that has a thread: use them. Then open the thread in this room, forward the message 'I have them until Friday' from it to the same room, and send it.

## Expected difference
Website stores: the copy without m.relates_to
App (before fix) stores: the copy with m.relates_to of the type m.thread

## Needs
A Matrix server with the accounts tester and mira (Mira Holm) and the room 'Harbour crew', which is not encrypted. It holds one message of mira, 'Who has the keys of the boat house?', and her answer to it in a thread, 'I have them until Friday'.
