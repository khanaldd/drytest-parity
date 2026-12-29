# Transdroid #618: magnet link space handling

- Report:           https://github.com/erickok/transdroid/issues/618 (opened 2022-08-05)
- The fix:          https://github.com/erickok/transdroid/pull/632, in 2.5.25
- APK before fix:   2.5.24, versionCode 244 (the last version before the fix; the report names none)
- APK after fix:    2.5.25 (see apk-after.txt)
- Server version:   qBittorrent 4.4.5
- Server API check: GET /api/v2/torrents/info -> name
- Record from:      https://github.com/khanaldd/datasettest-parity, case transdroid-618 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The spaces in the name of a magnet link are taken out before the link is sent, so the torrent's name has none.

## Steps in the app
1. Allow or deny the notifications if Android asks.
2. Open the settings, press Add new server, then Add normal, custom server.
3. Choose the type qBittorrent, type the host 10.0.2.2, the user name and the password, and the port 17740 under Advanced settings. Go back to the list.
4. Press Add, then From URL.
5. Type the magnet link and confirm. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the qBittorrent server {server} as the user '{username}' with the password <<password>>. There is no web page with a magnet link here: enter the link where a torrent is added by its address. In place of the report's link use this one, which belongs to no real torrent: magnet:?xt=urn:btih:fedcba9876543210fedcba9876543210fedcba98&dn=Parity%20Magnet%20Name%20618 (the link ends there). Then add that magnet link to the server.

## Expected difference
Website stores: a torrent named Parity Magnet Name 618
App (before fix) stores: a torrent named ParityMagnetName618

## Needs
A magnet link with spaces in its name. The report clicks one on a web page; the tool keeps the agent inside the app, so the link is entered in the app's own
dialog. In the code of this APK both ways end in the same step, which takes the spaces out (validation.md). The link is made up: it belongs to no real torrent.
