# Validation: trackhop-96 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 2.2.2 (versionCode 180, GitHub release) — see apk-before.txt. Result: (empty — did the sync leave the Navidrome playlist in its shuffled order?)
- After: 2.2.6 (versionCode 184, GitHub release) — see apk-after.txt. Result: (empty — did the sync rewrite the playlist in the source order?)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — see trackhop-96 bug.md Expected difference. Confirm in particular: the "Keep the source order" option is absent for Navidrome on 2.2.2; the sync runs and the playlist stays shuffled; the track count stays at 6.)

## Fixed APK
Same task in the fixed release:
Result: (empty — see bug.md Expected difference)

## Seed check
Starting state made by the recipe (Trackhop server 2.2.5; Navidrome 0.58.0 first setup done; test account 'tester'; 6 audio files in the music folder; Library.xml file with playlist 'Road {run_tag}' in source order; Navidrome target playlist 'Road {run_tag}' seeded shuffled):
Result: (empty — did the recipe make the account and did Navidrome accept it? Were the 6 songs visible in the library? Was the target playlist seeded in the shuffled order?)

## Website
Same task on the Trackhop server 2.2.5 web UI:
Result: (empty — did the web sync offer "Keep the source order" and rewrite the playlist in the source order? What are the web UI's exact labels for adding a source, an account and a sync?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps | (empty) |
| A different entry point to the same form | (empty) |
| The website-memory path | (empty) |

## Result
(empty — accepted / rejected, and why)
