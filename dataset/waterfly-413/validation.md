# Validation: waterfly-413 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 1.0.6 (versionCode 3241) — see apk-before.txt. Result: (empty)
- After: 1.0.7 (versionCode 3331) — see apk-after.txt. Result: (empty)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — was the transaction stored with bill_id "0"?)

## Fixed APK
Same task in 1.0.7:
Result: (empty — was the transaction stored with the bill 'Electricity'?)

## Seed check
Starting state made per run ([[prepare]]: accounts 'Checking' and 'Grocery Store', bill 'Electricity'):
Result: (empty)

## Website
Same task on Firefly III 6.1.18's web UI:
Result: (empty — was the transaction stored with the bill 'Electricity'?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps (search for the bill by name) | (empty) |
| A different entry point to the same transaction form | (empty) |
| The website-memory path | (empty) |
| Pick the bill without searching (scroll to it) — the bug may NOT appear here | (empty) |

## Result
(empty — accepted / rejected, and why)
