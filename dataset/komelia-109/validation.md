# Validation: komelia-109 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 0.18.3 (versionCode 17) — see apk-before.txt. Result: (empty)
- After: 0.18.4 (versionCode 18) — see apk-after.txt. Result: (empty)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — was 'Seed volume 1' stored as in progress on page 1 after going on to 'Seed volume 2'?)

## Fixed APK
Same task in 0.18.4:
Result: (empty — was 'Seed volume 1' stored as finished?)

## Seed check
Starting state (seed library with 'Seed volume 1' and 'Seed volume 2', no read progress; reader in
continuous mode):
Result: (empty — where is the continuous-mode setting, and did the sign-in setup switch it? See bug.md Needs.)

## Website
Same task on Komga 1.23.6's web UI:
Result: (empty — was 'Seed volume 1' stored as finished?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps (read to the last page, go on to the next book) | (empty) |
| A different entry point to the same book | (empty) |
| The website-memory path | (empty) |

## Result
(empty — accepted / rejected, and why)
