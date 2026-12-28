# Validation: invoiceninja-234 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 5.1.40 (versionCode UNVERIFIED, GitHub release) — see apk-before.txt. Result: (empty — was the picked product stored as a product line with a quantity?)
- After: 5.1.41 (versionCode UNVERIFIED, GitHub release) — see apk-after.txt. Result: (empty — was the picked product stored as an hourly task line, 2 hours?)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — see invoiceninja-234 bug.md Expected difference)

## Fixed APK
Same task in the fixed release:
Result: (empty — see bug.md Expected difference)

## Seed check
Starting state made by the recipe (first setup done; test account 'tester'):
Result: (empty — did the recipe make the account and did the server accept it? Was the Invoice Ninja account-creation path in recipe.py correct?)

## Website
Same task on Invoice Ninja 5.14.1's web UI:
Result: (empty — did the web invoice store one hourly task line, 2 hours? What are the web UI's exact labels for Settings, client, product and invoice? What are the exact invoice_item_type_id values for a task line vs a product line?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps | (empty) |
| A different entry point to the same form | (empty) |
| The website-memory path | (empty) |

## Result
(empty — accepted / rejected, and why)
