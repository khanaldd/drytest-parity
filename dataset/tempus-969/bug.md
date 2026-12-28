# Tempus #969: Adding a track through the playlist chooser can change the playlist visibility

- Report:           https://github.com/eddyizm/tempus/issues/969 (opened 2026-08-09)
- The fix:          https://github.com/eddyizm/tempus/pull/1029 ("Fixes #969"), in 4.26.1
- APK before fix:   4.25.5, versionCode 44
- APK after fix:    4.26.1, versionCode 46 (see apk-after.txt)
- Server version:   Navidrome 0.63.2
- Server API check: GET /rest/getPlaylists -> public, getPlaylist -> the songs
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/tempus-969 (read 2026-12-23)

## Symptom on the server (one sentence)
After a track is added to a public playlist from the app, the server has the playlist as private.

## Steps in the app (after connecting)
1. Open the album Parity Album.
2. Open the menu of a track that is not in the playlist.
3. Choose Add to playlist.
4. Tap the playlist Parity Public 969 and leave the switch alone. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the music server {server} as the user '{username}' with the password <<password>>. Then add the song 'Parity Track 2' to the existing playlist 'Parity Public 969', without touching the playlist's other settings.

## Expected difference
Website stores: the playlist is still public and has the new track
App (before fix) stores: the playlist is private and has the new track

## Needs
A Navidrome server with the account tester, one album (Parity Album by Parity Artist, Parity Track 1 to 4, silent files made by the site) and the public playlist 'Parity Public 969' that holds Parity Track 1.
