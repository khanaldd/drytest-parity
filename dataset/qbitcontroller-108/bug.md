# qBitController #108: Adding a torrent no longer respect default management mode

- Report:           https://github.com/bartuzen/qBitController/issues/108 (opened 2023-11-12)
- The fix:          commit 30b7113d1f ("Fix default Auto TMM option not working"), in 0.8.3
- APK before fix:   0.8.2, versionCode 15
- APK after fix:    0.8.3, versionCode 16 (see apk-after.txt)
- Server version:   qBittorrent 4.6.0
- Server API check: GET /api/v2/torrents/info -> auto_tmm and save_path
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/qbitcontroller-108 (read 2026-12-23)

## Symptom on the server (one sentence)
A torrent added from the app with the management mode 'Default' is stored in manual mode, though the server's default is automatic.

## Steps in the app (after connecting)
1. Tap Add Torrent.
2. Type a magnet link.
3. Leave the Torrent Management Mode at Default.
4. Tap Add. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the qBittorrent server {server} as the user '{username}' with the password <<password>>. Then add a torrent from a magnet link and leave its torrent management mode at the default.

## Expected difference
Website stores: the torrent is in automatic mode (auto_tmm true)
App (before fix) stores: the torrent is in manual mode (auto_tmm false)

## Needs
A qBittorrent server with the account tester, the default torrent management mode set to automatic, the category parity-cat with a folder of its own, and no torrent. It cannot reach any tracker or peer.
