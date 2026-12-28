# Validation: grocy-778 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 3.3.2 (versionCode 50, F-Droid) — see apk-before.txt. Result: (empty)
- After: 3.4.1 (versionCode 52, F-Droid) — see apk-after.txt. Result: (empty)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — was the price stored as 0.00?)

## Fixed APK
Same task in 3.4.1:
Result: (empty — was the price stored as 0.0015?)

## Seed check
Starting state made by the recipe (units Litre/Millilitre, conversion 1 Litre = 1000 Millilitres,
location Fridge, settings input 6 / display 2):
Result: (empty — did the recipe set the two decimal-places settings? See bug.md Needs: the
/settings form post is UNVERIFIED.)

## Website
Same task on grocy 4.0.3's web UI:
Result: (empty — was the stock entry price 0.0015?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps (make the product, then buy) | (empty) |
| A different entry point to the same purchase form | (empty) |
| The website-memory path | (empty) |

## Result
(empty — accepted / rejected, and why)
