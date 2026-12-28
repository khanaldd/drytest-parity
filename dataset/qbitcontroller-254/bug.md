# qBitController #254: "Torrent Content Layout" dropdown menu is broken

- Report:           https://github.com/Bartuzen/qBitController/issues/254 (opened 2026-01-16)
- The fix:          commit 523eeefb4e ("Fix no subfolder option in EditRssRuleScreen", "Closes #254"), in 2.2.0
- APK before fix:   2.1.0, versionCode 27
- APK after fix:    2.2.0 (see apk-after.txt)
- Server version:   qBittorrent 4.6.7
- Server API check: GET /api/v2/rss/rules -> torrentContentLayout of the rule
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/above-15-steps/qbitcontroller-254 (read 2026-12-23)

## Symptom on the server (one sentence)
An RSS rule saved from the app with "Don't create subfolder" is stored without a content layout (null, "Use Global Settings").

## Steps in the app (after connecting)
1. Open the RSS tab.
2. Tap the two-arrow icon (RSS downloader).
3. Add a rule with a name.
4. Open the rule.
5. Set Torrent Content Layout to "Don't create subfolder".
6. Tap Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the qBittorrent server {server} as the user '{username}' with the password <<password>>. Then add an RSS download rule whose torrent content layout does not create a subfolder, and save it.

## Expected difference
Website stores: the rule with torrentContentLayout "NoSubfolder"
App (before fix) stores: the rule with torrentContentLayout null

## Needs
A qBittorrent server with the account tester, RSS and its automatic downloads on, one feed (Parity Feed) and the category parity-cat, and no RSS rule. It cannot reach any tracker or peer.

## Length
The crawl's proof filled the whole rule (words to match, category, feed): 16 actions after the sign-in. The agents here get the report as the reporter wrote it, and it asks for the layout only, so the shortest way is shorter than that.
