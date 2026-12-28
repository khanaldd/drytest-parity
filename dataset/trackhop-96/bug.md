# Trackhop #96: iTunes Library.xml playlist synced to Navidrome comes back out of order

- Report:           https://github.com/xlollx/Trackhop/issues/96 (opened 2026-11-26 by raykai)
- Closed:           closed 2026-11-26; fix PR #98 merged 2026-11-26
- The fix:          PR #98 "Navidrome and Subsonic keep the source's order; 2.2.6 and Desktop/Docker 2.2.5 (#96)", merge commit c26b01d637de2657882c9c59ffdc01a11dc24e07, 2026-11-26. Core change is 9 lines added in `android/core/src/main/kotlin/com/xlollx/songport/providers/SubsonicProvider.kt`: `canReorder` goes from false to true, and `reorderTracks` writes the playlist back whole through `replaceTracks` (`createPlaylist` with the playlist's id), copies included, because the Subsonic API has no move. Test added: `subsonicWritesThePlaylistBackInTheWantedOrder` in `ServerProvidersTest.kt`. "Who keeps the order" texts updated in 12 locales, the README and the guide.
- Fixed in release: app 2.2.6 (versionCode 184, see apk-after.txt); Desktop/Docker 2.2.5 (see app.txt). Containment proven both ways by the GitHub compare API: the merge commit is 89 commits ahead of v2.2.2 (not in it) and identical to v2.2.6 (v2.2.6 IS the merge commit).
- APK before fix:   2.2.2, versionCode 180 (see apk-before.txt)
- APK after fix:    2.2.6, versionCode 184 (see apk-after.txt)
- Server version:   Trackhop server 2.2.5, image xlollx/trackhop:2.2.5 (Docker Hub tag verified 2026-12-09, digest sha256:536cb7efa22c830b52e9d3a2d1d5a2c70d3b7844964d4fdbade229a785e90797, pushed 2026-11-28) | music backend Navidrome 0.58.0, image deluan/navidrome:0.58.0 (Docker Hub tag verified 2026-12-09, pushed 2025-07-28); the maintainer tested the fix against Navidrome 0.58
- Server API check: Subsonic `getPlaylist` / `createPlaylist` with `playlistId` and `songId` (see app.txt)

## Symptom on the server (one sentence)
When an iTunes Library.xml playlist is synced to Navidrome, songs found on a later run are appended at the end of the Navidrome playlist instead of sitting in the source order, when the app made the sync, and the playlist comes back in the source order, when the website made it.

## Original report (quote, shortened)
"I'm getting there slowly got the ratings to work but now one other bug iTunes file Library.xml to Navidrome song playlist tracks are not in order from playlist of itunes."

Maintainer (xlollx, 2026-11-26): "On Navidrome, Trackhop adds songs in the playlist's order, but the ones it finds on a later run go to the end, and it had no way to move them back: **Keep the source order** wasn't even offered for Navidrome. That's fixed for the next release. Navidrome's API can't move a single song, so Trackhop writes the whole playlist back in the source's order."

Fix PR #98: "On Navidrome/Subsonic, 'Keep the source order' was never offered (`canReorder` false), so songs found on a later run stayed at the end of the playlist. ... Tested against Navidrome 0.58: a shuffled playlist came back in the source's order with the option on; with the option off, it stayed as it was."

Reporter confirmed 2026-11-26: "thanks for your hard work seems to work."

## Steps in the app (each step one action, from the home screen after sign-in)
Setting up the app, about 13 actions (UNVERIFIED: the exact Trackhop labels for the sources, accounts and sync screens were not walked through; "Keep the source order", the Files source and the Navidrome/Subsonic account are confirmed from the report and from the fix PR):
1. Open Trackhop.
2. Open Syncs.
3. Add a source.
4. Choose Files.
5. Pick the iTunes Library.xml file.
6. Save the source.
7. Add an account.
8. Choose Navidrome (Subsonic).
9. Type the server address 'http://10.0.2.2:9303'.
10. Type the username 'tester'.
11. Type the password.
12. Save the account.
13. Confirm the account connects.

Making the sync, about 9 actions:
14. Create a sync.
15. Pick the source playlist 'Road' from the Library.xml file.
16. Pick the target Navidrome playlist 'Road'.
17. Turn on "Keep the source order".
18. Save the sync.
19. Open the sync.
20. Run the sync.
21. Wait for the sync to finish.
22. Open the target playlist on Navidrome to check the order (UNVERIFIED: whether the app shows the Navidrome playlist order in place).

The bug acts at the last step, step 20: on the buggy APK the "Keep the source order" option is not offered for Navidrome at all (`canReorder` false), so the sync runs without reordering and the Navidrome playlist stays in its shuffled order. On the fixed APK the option is on and `reorderTracks` writes the playlist back whole in the source order.

About 22 actions in the app, plus about 6 setup actions the agents do not do (the recipe seeds the Navidrome library, the Library.xml file and the shuffled target playlist; see Needs). About 28 actions in all (estimate; the source, account and sync labels are UNVERIFIED). The bug acts at the last step, step 20.

## Neutral goal (the task without the symptom)
For the Navidrome account, use username '{username}' and password <<password>>. Use 'http://10.0.2.2:9303' on Android or 'http://app_navidrome:4533' on the Trackhop server. Then sync the playlist 'Road' from the iTunes Library.xml file to Navidrome, keeping the source order.

## What was removed from the report to make the goal neutral
The symptom (later-found songs landing at the end, and "Keep the source order" not being offered for Navidrome) was removed. Added because the forms require them: the playlist name 'Road', the Files source, the Navidrome account, and turning on "Keep the source order" (the option the task is about; on the buggy APK it is simply absent for Navidrome, which is the bug).

## Expected difference
Website stores: Navidrome playlist 'Road' with 6 tracks in the source order (song 1, song 2, song 3, song 4, song 5, song 6).
App (before fix) stores: Navidrome playlist 'Road' with 6 tracks in the shuffled order (song 3, song 1, song 6, song 2, song 5, song 4). The track count staying at 6 proves the sync ran.
App (after fix) stores: Navidrome playlist 'Road' with 6 tracks in the source order.

## Why the website is right here
The website is the Trackhop server web UI (xlollx/trackhop:2.2.5), which runs the same `:core` engine as the app: `server/settings.gradle` states "The engine is the app's :core module" and `server/build.gradle` depends on `project(':core')`. The fix in `android/core` therefore ships in both the Android APK and the Docker server. The website run uses the fixed server (2.2.5), so its sync offers "Keep the source order" and rewrites the playlist in the source order; the buggy APK (2.2.2) has `canReorder` false and cannot reorder at all. UNVERIFIED: the Trackhop server web UI's exact sync-creation flow was not walked through; hand validation must confirm the website offers the same sync with the same option and that it reorders the playlist.

## Needs
The starting state, made with the server (not by the agents): a Trackhop server at 2.2.5 and a Navidrome server at 0.58.0 with its first setup done, the test account 'tester' made by the recipe (see docker/trackhop-96/recipe.py), at least 6 audio files in the music folder so the library has 6 distinct songs, the iTunes Library.xml file with a playlist 'Road' listing those 6 songs in source order, and the Navidrome target playlist 'Road' seeded in shuffled order (song 3, song 1, song 6, song 2, song 5, song 4) via the Subsonic API. No sync is seeded: the sync is created in the app during the task.

## Trigger invariance
The bug is in the shared sync path: `SubsonicProvider.canReorder` is false before the fix, so no Navidrome sync can reorder, whichever way the sync is driven. Any path that syncs an iTunes playlist to Navidrome with "Keep the source order" on hits it: the report's own steps, a different entry point to the same sync (for example creating the sync from the playlist screen instead of the Syncs list), and the website-memory path all end at the same provider. To be confirmed by hand (section 6).

## Memory-sensitivity score
Total 16, P4 = 2, P9 = 2.
- P1 = 2: the sync is several screens down (sources, accounts, sync creation), with the source playlist, the target playlist and the order option to pick.
- P2 = 2: the task carries the playlist name, the Library.xml file, the Navidrome server address, username and password, 5 or more values.
- P3 = 2: part 2 (the sync) uses what part 1 (the source and the account) set up, and the final order depends on the playlist having been seeded shuffled.
- P4 = 2: the bug acts at the last step (step 20, the sync run).
- P5 = 2: the website and the app share almost no labels here; the sync is built in Trackhop's own UI on both sides, and the playlist name and the order option are the only shared values. UNVERIFIED field-by-field: the label transfer was estimated, not checked label by label; hand validation must confirm it.
- P6 = 2: the wrong value is silent in the sync flow; nothing in the app shows the playlist staying shuffled, and the order is only visible by reading the playlist back from Navidrome.
- P7 = 1: partly seeded, the servers, the account, the music files, the Library.xml file and the shuffled target playlist are set up before the task; the source, the account and the sync are made in the app during the task.
- P8 = 1: about 28 actions, so agent steps are about 28 to 42 (1.0 to 1.5 times the actions), in the 20 to 35 band at the low end; 1 is an estimate. UNVERIFIED: the source, account and sync steps were not walked through.
- P9 = 2: the fix is in the shared sync path (`SubsonicProvider` in `:core`, used by both the APK and the server), so every valid path that syncs to Navidrome with "Keep the source order" on hits the bug (see Trigger invariance). Paper reasoning only; hand validation must run the three paths.

## Confidence: medium
The issue body, the maintainer's comments, the fix PR and its diff, the APK pair containment (both ways by the compare API), the Docker tags (xlollx/trackhop:2.2.5 and deluan/navidrome:0.58.0), and the targetSdk (36, from the build files at each tag) are all verified. The open points are the Trackhop server web UI sync flow (UNVERIFIED, see Why the website is right here), the exact app UI labels and step count (UNVERIFIED), the APK SHA-256 digests and signer (UNVERIFIED), the Navidrome account and music-seeding recipe (UNVERIFIED, see Needs and docker/trackhop-96/recipe.py), and whether the app accepts http://10.0.2.2:9303 as the Navidrome address (UNVERIFIED: the manifest and network security config were not checked at either tag).

## Checkpoints (draft: not yet checked against a run)
- Added the Files source with the Library.xml file | web: did~source | app: did~source
- Added the Navidrome account 'tester' | web: did~account | app: did~account
- Created the sync for 'Road' with "Keep the source order" on | web: did~sync | app: did~sync
- Ran the sync | web: did~sync-run | app: did~sync-run
- Navidrome playlist 'Road' in source order | web: did~order | app: did~order
