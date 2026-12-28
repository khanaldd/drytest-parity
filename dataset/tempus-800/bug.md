# Tempus #800: Editing the playlist breaks the track list in it

- Report:           https://github.com/eddyizm/tempus/issues/800 (opened 2026-06-20)
- The fix:          https://github.com/eddyizm/tempus/pull/1041 ("Fixes #800"), in 4.26.1
- APK before fix:   4.25.5, versionCode 44
- APK after fix:    4.26.1, versionCode 46 (see apk-after.txt)
- Server version:   Navidrome 0.63.2
- Server API check: GET /rest/getPlaylists and getPlaylist -> the songs in their order
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/above-15-steps/tempus-800 (read 2026-12-23)

## Symptom on the server (one sentence)
After a playlist is edited from the menu in the list of playlists and saved, the server has the old songs followed by the edited list.

## Steps in the app (after connecting)
1. Open the library and the album Parity Album, or a song.
2. Add several songs to a new playlist.
3. Open the list of playlists.
4. Open the menu of the playlist there and choose to edit it.
5. Change its name, its songs or their order (the report calls this step optional).
6. Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the music server {server} as the user '{username}' with the password <<password>>. Then create a playlist with several tracks, change it with the menu of the playlist in the list of playlists, and save it.

## Expected difference
Website stores: the playlist holds exactly the songs of the edited list, in that order
App (before fix) stores: the old songs stay and the edited list is added after them, so songs appear twice

## Needs
A Navidrome server with the account tester and one album (Parity Album by Parity Artist, Parity Track 1 to 4, silent files made by the site), and no playlist.
