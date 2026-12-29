# keepIT #22: Pasting multiple lines into a list puts all data on a single list.

- Report:           https://github.com/Richy1989/keepIT/issues/22 (opened 2026-10-11 by TrippyHippyDan)
- The fix:          commit 6782afa6 (2026-10-11), in release 1.0.0: every pasted line becomes an item
- APK before fix:   1.0.0-beta.1, versionCode 1000001
- APK after fix:    1.0.0 (see apk-after.txt)
- Server version:   keepIT 1.0.0
- Server API check: GET /api/notes -> checklistItems[].text
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/keepit-22; a copy is in proof/

## Symptom on the server (one sentence)
The checklist is stored with one item that holds all three lines.

## Steps in the app (after connecting)
1. Choose New note, switch it to a checklist and type the title.
2. Paste the three lines into the first list item. This is where the bug acts.
3. Choose Save and close; the app sends the note to the server some seconds later.

## Neutral goal (the task without the symptom)
Sign in to the keepIT server {server} with the email '{email}' and the password <<password>>. Then make a new checklist with the title 'Parity Groceries 22', put these three lines into its list as one pasted text, and save it:
1 yellow onion
2 cloves garlic
1 15oz. can petite diced tomatoes

## Expected difference
Website stores: the checklist with three items
App (before fix) stores: the checklist with one item

## Needs
A keepIT server with the account tester@example.com and no note. The three lines are the report's own; the agents get them as text.
