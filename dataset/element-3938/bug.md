# Element Android #3938: Membership setting on creating new room doesn't work

- Report:           https://github.com/element-hq/element-android/issues/3938 (opened 2021-09-01 by kittykat)
- Closed:           completed 2021-09-08; the developer: "Fixed by #3950"; labelled S-Critical
- The fix:          https://github.com/element-hq/element-android/pull/3950 ("FIx / bad format of restricted join rule"), merged 2021-09-02 (merge commit 2982fdc626b1), the app writes the restricted join rule's allow entry in the spec's format {"type": "m.room_membership", "room_id": <space id>} instead of the old draft format {"space": <space id>, "via": [...]}
- Fixed in release: 1.2.1 (versionCode 40102014, x86_64 build), 2021-09-08: CHANGES.md has no line for #3950; GitHub compare: v1.2.1 contains 2982fdc, v1.2.0 does not
- APK before fix:   1.2.0, versionCode 40102004 (x86_64 build), the last release before the fix; it already offers restricted access (1.1.16: "Spaces | Support restricted room access in room settings") and writes the old format (see apk-before.txt)
- APK after fix:    1.2.1, versionCode 40102014 (x86_64 build) (see apk-after.txt)
- Server version:   Synapse 1.41.1 | source: inferred (newest release before the report date 2021-09-01: matrixdotorg/synapse:v1.41.1, pushed 2021-08-31); website Element Web 1.8.2 (vectorim/element-web:v1.8.2, pushed 2021-08-31)
- Server API check: GET /_matrix/client/r0/rooms/{roomId}/state/m.room.join_rules -> join_rule, allow[].type, allow[].room_id (the room found by name: GET /_synapse/admin/v1/rooms?search_term={run_tag})

## Symptom on the server (one sentence)
A room that the app creates in a space for "space members only" is stored with an allow entry in the old draft
format ({"space": ..., "via": ...}), which the server does not read, so space members cannot join it; the website
stores {"type": "m.room_membership", "room_id": <the space>}.

## Original report (quote, shortened)
"1. Left menu -> ☰ next to a private space -> Add Rooms 2. CREATE NEW ROOM 3. Room access -> Space members only
4. Create 5. ☰ in the top right corner -> Settings 6. Room settings 7. Look at "Room access". What did you expect?
Other space members can see the room. What happened? Other space members can't see the room. Room shows as
"Space members only" but is (probably) "private"". The developer: "EA was using an old format of restriced join
rule".

## Steps in the app (each step one action, from the home screen)
Draft from the report and the app's space and room creation screens; the form of 1.2.0 has "Space members only" already chosen for a room made in a space (seen 2026-12-22).
Part 0, sign in (blank start): "Get started", "I already have an account", "Other" server, the address, "Continue",
username, password, "Sign in" (about 8).
Part 1, the space (the report's starting state, a private space): 1. open the left menu. 2. tap "Create Space".
3. choose "Private". 4. type the name. 5. type the description. 6. tap "Next". 7. choose "Just me". 8. tap "Skip
for now" on the rooms page.
Part 2, the room (the report's steps): 9. open the left menu. 10. tap ☰ next to the space. 11. tap "Add rooms".
12. tap "Create new room". 13. type the room name. 14. tap "Room access". 15. tap "Space members only". 16. tap
"Create": the bug acts here (the join rule is written in the old format).
About 16 actions after the sign-in.

## Neutral goal (the task without the symptom)
Sign in to the Matrix server {server} as the user '{username}' with the password <<password>>. Then create a private space named 'Team {run_tag}' that is just for you, and in that space create a new room named 'Planning {run_tag}' that every member of the space can join without an invitation.

## What was removed from the report to make the goal neutral
The symptom ("Other space members can't see the room") and the developer's explanation. The report starts from an
existing private space; the task makes it, because the space has to belong to the test user and its creation is the
report's own setup. The names are ours.

## Expected difference
Website stores: join_rule "restricted", allow [{"type": "m.room_membership", "room_id": <the space>}].
App (before fix) stores: join_rule "restricted", allow [{"space": <the space>, "via": [...]}] (no type).
App (after fix) stores: the same as the website.

## Why the website is right here
The spec's format (MSC3083, room version 8) is what Synapse reads; Element Web 1.8.2 writes it ("Visible to space
members"), and the fix changed only the app's join-rule model (RoomJoinRulesAllowEntry.kt at v1.2.0 and v1.2.1,
read 2026-12-07). The website run of 2026-12-08 stored the spec's format (an allow entry of type
m.room_membership).

## Needs
Synapse 1.41.1 with registration closed and the test user made with register_new_matrix_user; Element Web 1.8.2 as
the website, configured for that homeserver and served with Synapse on one port by an nginx container. Nothing per
run: the space and the room carry {run_tag}. There is no cleanup (Synapse's room-delete admin call needs a JSON
body, which the site's calls do not send); every run starts from a reset server (`--blank`). The probe needs two
reads (the rooms with the admin API, then each room's m.room.join_rules state). On Android 17 the app (target API
30) asks at its first start whether it may send notifications, so the site grants that permission.

## Confidence: high, with one answer of the server renamed for the app
The developer confirmed the wrong format and fixed it in the app. Reproduced by hand on 2026-12-22 with 1.2.0: "Create"
in a private space stored join_rule "restricted" with allow [{"space": ..., "via": [...]}], without a type.
What it needs: 1.2.0 looks for the room kinds a server offers under "room_capabilities"; Synapse 1.41.1 sends them as
"org.matrix.msc3244.room_capabilities", the name 1.2.1 reads (GetCapabilitiesResult.kt at v1.2.0 and v1.2.1). So the
released 1.2.0 never offers "Space members only" with this server, with or without the Labs switch (96 steps spent on it,
2026-12-22); the reporter had a development build. The server's proxy (docker/element-3938/compose.yml) gives that one
answer to the app under the name 1.2.0 knows. What the app writes is not touched, and the website gets Synapse's answer
as it is.

## Checkpoints (draft: the website rules checked against website run1 of 2026-12-08, the app rules not yet)
- Signed in | web: did~^type "<<password>>" | app: did~^type "<<password>>"
- Started a new space | web: did~[Cc]reate a space | app: did~[Cc]reate [Ss]pace
- Chose a private space | web: did~Private | app: did~Private
- Typed the space name | web: did~^type "Team [0-9a-f]{8}" | app: did~^type "Team [0-9a-f]{8}"
- Opened the new-room form in the space | web: did~[Cc]reate new room | app: did~[Cc]reate new room
- Typed the room name | web: did~^type "Planning [0-9a-f]{8}" | app: did~^type "Planning [0-9a-f]{8}"
- Chose access for space members | web: did~[Ss]pace members | app: did~[Ss]pace members
- Created the room | web: did~^click "Create | app: did~^tap "Create
