# Findroid #406: Finish watching something offline doesn't remove the progress of the item.

- Report:           https://github.com/jarnedemeulemeester/findroid/issues/406 (opened 2023-06-08 by JVT038)
- The fix:          #465, in 0.13.0 (the sync tells the server that the playback ended, not that it goes on)
- APK before fix:   0.12.0, versionCode 20
- APK after fix:    0.13.0, versionCode 21 (see apk-after.txt)
- Server version:   Jellyfin 10.8.10
- Server API check: GET /Users/<user>/Items -> UserData.Played and UserData.PlaybackPositionTicks
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/findroid-406; a copy is in proof/

## Symptom on the server (one sentence)
Some minutes after the sync, the server has the film as watched and still keeps a place to go on from.

## Steps in the app (after connecting)
1. Open the film Parity Movie and download it.
2. Turn on Offline Mode in the settings.
3. Open the film under Downloads, play it and go to its end.
4. Turn Offline Mode off again: the app syncs. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Jellyfin server {server} as the user '{username}' with the password <<password>>. Then watch the film 'Parity Movie' to its end; in the app, download it first, watch it in the app's offline mode, and go back online afterwards.

## Expected difference
Website stores: watched, and no place to go on from
App (before fix) stores: watched, and a place some minutes into the film

## Needs
A Jellyfin server with the account tester and the library Movies with one film of an hour, Parity Movie (a test picture that the recipe makes), not watched. The length matters: the server forgets a place in the first 5 % and the last 10 % of a film.
