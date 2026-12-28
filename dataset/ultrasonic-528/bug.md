# Ultrasonic #528: Saving playlists does not work

- Report:           https://github.com/ultrasonic/ultrasonic/issues/528 (opened 2021-06-19 by Sohalt)
- Closed:           completed 2021-06-21, by the merge of pull request #529; the developer: "This is a bug I introduced in 2.21."
- The fix:          https://github.com/ultrasonic/ultrasonic/pull/529 ("Fix save playlist"), merged 2021-06-21 (merge commit 6fca6d918c1f410ab30484578c7856308ce26cfe), `MusicService.createPlaylist` and its implementations take a nullable id and name, so the player screen's call `createPlaylist(null, playlistName, entries)` for a new playlist (PlayerFragment.java line 1132 at 2.21.0) no longer fails Kotlin's non-null parameter check before any request is sent
- Fixed in release: 2.22.0 (versionCode 94): "#528: Saving playlists does not work."
- APK before fix:   2.21.0, versionCode 93, the reporter's version ("Ultrasonic version: 2.21.0") (see apk-before.txt)
- APK after fix:    2.22.0, versionCode 94 (see apk-after.txt)
- Server version:   Navidrome 0.43.0 | source: inferred (the report names no server; Navidrome 0.43.0, released 2021-05-24, is the newest Navidrome release before the report date; Docker image deluan/navidrome:0.43.0, pushed 2021-05-24)
- Server API check: GET /rest/getPlaylists -> playlist name, songCount; GET /rest/getPlaylist?id={id} -> entry[].title, in order (Subsonic API, http://www.subsonic.org/pages/api.jsp; routed by Navidrome 0.43.0 in server/subsonic/api.go)

## Symptom on the server (one sentence)
When the user queues four songs in the app and saves the queue as the new playlist 'Road trip {run_tag}', the server
stores no playlist (the app fails before it sends the request); when the website makes the same playlist, the server
stores it with the four songs in order.

## Original report (quote, shortened)
"Trying to save a playlist results in a toast with an error message about a non null parameter being null. The
playlist is not saved." Steps: "Queue some songs and try to save the queue as a playlist." "Ultrasonic version:
2.21.0". The developer: "This is a bug I introduced in 2.21."

## Steps in the app (each step one action, from the home screen)
Draft from the report and the 2.21.0 sources (res/menu/select_song_context.xml, res/menu/navigation.xml,
res/menu/nowplaying.xml, PlayerFragment.java); the screens of 2.21.0 are UNVERIFIED.
Part 0, sign in (blank start): add the server (name, address, username, password, save): about 8 actions, UNVERIFIED.
Part 1, queue two songs of the first album (the report's "Queue some songs"):
1. Tap "Artists" on the home screen.
2. Tap 'Parity Artist'.
3. Tap the album 'First Album'.
4. Long-press 'Song One'.  5. Tap "Play Last".
6. Long-press 'Song Three'.  7. Tap "Play Last".
Part 2, queue two songs of the second album:
8. Press Back (the artist's albums).
9. Tap the album 'Second Album'.
10. Long-press 'Song Six'.  11. Tap "Play Last".
12. Long-press 'Song Eight'.  13. Tap "Play Last".
Part 3, save the queue (the report's "try to save the queue as a playlist"):
14. Open the navigation drawer.
15. Tap "Now Playing".
16. Tap "Save Playlist" (in the toolbar, or in its overflow menu: one more action).
17. Type 'Road trip {run_tag}' into the field under "Enter the playlist name:".
18. Tap "Save". This is where the bug acts: 2.21.0 shows "Failed to save playlist, please try later." with the
    null-parameter message, and nothing reaches the server.
About 18 actions after the sign-in. The album screen's bottom bar can also queue checked songs, but its buttons are
icons without labels (res/layout/album_buttons.xml); every way ends at "Save Playlist", the only way 2.21.0 makes a
new playlist.

## Neutral goal (the task without the symptom)
Sign in to the music server {server} as the user '{username}' with the password <<password>>. Then make a new playlist named 'Road trip {run_tag}' with these four songs, in this order: 'Song One' and 'Song Three' from the album 'First Album', then 'Song Six' and 'Song Eight' from the album 'Second Album' (both albums are by 'Parity Artist').

## What was removed from the report to make the goal neutral
The error toast, "The playlist is not saved" and the developer's explanation. The report names no songs, albums or
playlist name: the artist, the two albums, the four songs and the playlist's name are ours. The songs come from two
albums so that the queue is built in several steps, as the report's "Queue some songs" does; the run's tag is in the
playlist's name so each run makes and removes its own playlist.

## Expected difference
Website stores: a playlist 'Road trip {run_tag}' with 4 entries: Song One, Song Three, Song Six, Song Eight.
App (before fix) stores: no playlist named 'Road trip {run_tag}'.
App (after fix) stores: the same as the website (UNVERIFIED until the first run).

## Why the website is right here
Navidrome's web UI makes a playlist through its own dialog (ui/src/dialogs/AddToPlaylistDialog.js and
SelectPlaylistInput.js at v0.43.0: "Add to Playlist", then 'Create "<name>"'), and other Subsonic clients make
playlists with the same server. The developer called it "a bug I introduced in 2.21"; the fix changes only the app
(the id parameter of createPlaylist becomes nullable).

## Needs
Navidrome 0.43.0 with the test account (the first admin, made through Navidrome's first-run form "Create Admin") and a
music folder with one artist 'Parity Artist' and two albums: 'First Album' (Song One to Song Four) and 'Second Album'
(Song Five to Song Eight), as eight short audio files with ID3 tags (artist, album, title, track number), written by
the recipe before the server's first scan. No playlist exists before the task. Per run, [[cleanup]] finds the
playlists whose name holds the run tag (GET /rest/getPlaylists) and deletes them (/rest/deletePlaylist?id=).

## Confidence: medium
The developer confirmed the cause and the release notes of 2.22.0 name the fix; the cause (a null id for every new
playlist) does not depend on the server. The server is inferred (the reporter named none), the app's screens are read
from the 2.21.0 sources, and the probes need the Subsonic API's query-parameter authentication (u, t, s), not a header.

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Signed in | web: did~^type "<<password>>" | app: did~^type "<<password>>"
- Queued songs | web: did~[Aa]dd to (queue|playlist)|[Pp]lay | app: did~[Pp]lay|[Ee]nqueue|[Aa]dd to queue|[Ss]huffle|[Rr]andom
- Opened Save Playlist | web: did~[Pp]laylist | app: did~^tap "Save Playlist
- Named the playlist | web: did~^type "[^"]+ [0-9a-f]{8}" | app: did~^type "[^"]+ [0-9a-f]{8}"
- Saved the playlist | web: did~^click "(Add|Create|Save|OK) | app: did~^tap "(SAVE|Save|OK)"$

