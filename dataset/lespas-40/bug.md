# Les Pas #40: Unhiding Albums Deletes Any Pictures Stored in Any Albums with the Same Name

- Report:           https://github.com/scubajeff/lespas/issues/40 (opened 2022-01-22 by MetalNeo)
- The fix:          commit f8b072e109ee, 'prevent un-hiding album that has same name already existed in album list, fixes #40' (2022-01-23, named in the proof), in 2.4.6
- APK before fix:   2.4.5, versionCode 45
- APK after fix:    2.4.6, versionCode 46 (see apk-after.txt)
- Server version:   Nextcloud 23.0.0 (the report names none; the proof's version, of the report's time)
- Server API check: PROPFIND /remote.php/dav/files/tester/ -> the pictures and their contents (docker/lespas-40/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity; a copy is in proof/

## Symptom on the server (one sentence)
After the hidden album was shown again, the picture of the second album with the same name is nowhere in the account; the first album's picture lies in its place.

## Steps in the app (after connecting)
1. Press the plus button and pick the picture in Download/First.
2. Create a new album with a name of your own; the app sends it to the server.
3. Press long on the album and choose Hide.
4. Press the plus button and pick the picture in Download/Second.
5. Create a new album with the same name.
6. Open the menu, choose Unhide and tick the hidden album.
7. Press Unhide. This is where the bug acts: the folder of the second album is replaced.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Two different pictures, both named picture.jpg, are on this device: the one in the folder First is for the first album, the one in the folder Second for the second album. On the website an album is a folder, and its file chooser gives the picture of the folder First the first time and the picture of the folder Second the next time. Then make an album with the first picture on the server and hide it (on the website: put a dot in front of the folder's name). After that make another album with the same original name and the second picture in it. Then unhide the first album (on the website: give the folder its original name back).

## Expected difference
Website stores: both pictures are still stored (the website refuses the name; the fixed app does not offer to unhide the album)
App (before fix) stores: only the first picture is stored, in the folder of the second album

## Needs
A Nextcloud server with the account tester and no picture; two different pictures, First/picture.jpg and Second/picture.jpg, in the phone's Download folder and in the website's file chooser.
