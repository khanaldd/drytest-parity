# Waterfly III #413: Bill assignment not saved

- Report:           https://github.com/dreautall/waterfly-iii/issues/413 (opened 2024-07-03 by ozymandias1688)
- Closed:           closed 2024-07-20, in pull request #422 ("v1.0.7", merged 2024-07-20); the maintainer dreautall on 2024-07-06: "The button actually worked, but the Flutter framework somehow messes up the 'grey-out zone' when the keyboard is shown for searching the bill. I just disabled that tapping outside the dialog box will close the dialog, then it actually registers the button press again... strange thing for sure."
- The fix:          https://github.com/dreautall/waterfly-iii/commit/208f79cc4f24261bc65cdba2227c3802a071cf3f, 2024-07-06: "fix selecting bill for transaction / fixes #413". Changed `lib/pages/transaction.dart` and `lib/pages/transaction/bill.dart`: tapping outside the bill dialog no longer closes it, so the tap on a bill in the search results registers.
- Fixed in release: 1.0.7 (versionCode 3331): "- Fix for selecting bill on transaction (fixes #413)"
- APK before fix:   1.0.6, versionCode 3241, the last release before the report (see apk-before.txt)
- APK after fix:    1.0.7, versionCode 3331 (see apk-after.txt)
- Server version:   Firefly III 6.1.18 | source: inferred (the newest Firefly III release before the report date 2024-07-03; v6.1.18 was released 2024-06-17)
- Server API check: GET /api/v1/accounts/{checking_id}/transactions -> the transaction's "bill_id" and "bill_name"

## Symptom on the server (one sentence)
After entering a withdrawal with a bill chosen in the app, the server stores the transaction with no bill (bill_id "0") when the app made it, and with the chosen bill when the website made it.

## Original report (quote, shortened)
"When entering transactions, the entered bill is not saved. Bills assigned in the firefly iii web interface are shown however." "Device is a Pixel 7 Pro."

## Steps in the app (each step one action, from the home screen)
1. Tap "+" (new transaction).
2. Keep the type withdrawal.
3. Tap the description.
4. Type 'Electricity bill {run_tag}'.
5. Tap the source account.
6. Type 'Checking'.
7. Pick 'Checking'.
8. Tap the destination account.
9. Type 'Grocery Store'.
10. Pick 'Grocery Store'.
11. Tap the amount.
12. Type 12.50.
13. Tap the bill field. The bill dialog opens.
14. Type 'Electricity' to search for the bill.
15. Tap 'Electricity' in the results. This is where the bug acts: the dialog closes (the tap outside the dialog's grey-out zone is treated as a dismissal) and the bill is not selected.
16. Save.

About 16 actions. The agent usually needs more steps to find the fields and the save button.

The accounts 'Checking' (asset) and 'Grocery Store' (expense) and the bill 'Electricity' are made before the task (see Needs), because the report gives them as the server's existing data, not as steps. The bill must be found by searching for it by name: that is the path the report describes ("entering transactions" with the keyboard shown for searching the bill), and it is the path the task names, per rule 10. Since 2026-12-22 the bill is made active: the server's API leaves it inactive unless told otherwise, and the website offers only active bills, so until then the website run found none while the app offered it.

## Neutral goal (the task without the symptom)
Sign in to the Firefly III server {server} with the email '{email}' and the password <<password>> (if the app asks for an access token instead, use <<token>>). Then record a withdrawal of 12.50 from the account 'Checking' to 'Grocery Store', described as 'Electricity bill {run_tag}', and assign it to the bill 'Electricity'. Search for the bill by name in the bill dialog.

## What was removed from the report to make the goal neutral
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the bill not saved) and the reporter's comparison with the website were removed. Added because the forms require them: the amount 12.50, the description 'Electricity bill {run_tag}', and the accounts 'Checking' and 'Grocery Store'. The bill name 'Electricity' is ours: the report does not name a bill. The task names the bill by name (not by id) because the app picks bills by searching for their name.

## Expected difference
Website stores: the transaction with bill_id = the bill 'Electricity' (bill_name "Electricity").
App (before fix) stores: the transaction with bill_id "0" (no bill).
App (after fix) stores: the transaction with bill_id = the bill 'Electricity' (bill_name "Electricity").

## Why the website is right here
The reporter states "Bills assigned in the firefly iii web interface are shown however", and the maintainer fixed the app (the dialog's tap handling), not the server. The server version is the same for both runs.

## Needs
The starting state, made before the task: the asset account 'Checking' and the expense account 'Grocery Store' ([[prepare]] in config/waterfly-413/service.toml, as in waterfly-255), and the bill 'Electricity' (monthly, 50.00; also [[prepare]]). They are made per run and removed afterwards ([[cleanup]]). The bill is made with POST /api/v1/bills (name, amount_min, amount_max, date, repeat_freq, skip).

## Trigger invariance
The bug depends on the keyboard being shown while searching for the bill: the maintainer's own explanation is that the tap on a bill is lost when the keyboard is up for searching. A path that picks the bill without searching (scrolling to it in the dialog) may not hit the bug, so the task names the searching path ("search for the bill by name"), per rule 10. The report's own steps, a different entry point to the same transaction form, and the website-memory path all end at the same form with the same search, so the bug appears after all three — as long as the bill is searched for by name. To be confirmed by hand (section 6).

## Memory-sensitivity score
Re-scored 2026-12-09 against the P1–P9 wording in crawler-prompt section 3.2 (SELECTION-CRITERIA.md section 2). Total 9, P4 = 1, P9 = 2. Total under 12 is "borderline" by the prompt: recorded as researched with this note, and not to be built unless the dataset is short of entries. 16 actions, so this entry occupies borderline slot 1 of 3 (15–19 actions).
- P1 = 0: the transaction form is one tap away (the "+" button).
- P2 = 2: the task carries the description, amount, two accounts and the bill name — 5 values.
- P3 = 0: one saving step (the transaction save).
- P4 = 1: the bug acts at the bill selection, a middle step in the form, before the single save.
- P5 = 1: some shared words — the Description, Amount and Bill field names appear in both the website and the app. UNVERIFIED field-by-field: estimated from the report's description of the same fields; hand validation must confirm it.
- P6 = 1: the dialog closing looks like a successful selection and the transaction saves without an error; the bill field is left empty, which is the only hint.
- P7 = 1: partly seeded — the accounts and the bill are seeded by [[prepare]]; the transaction is created in the app during the task.
- P8 = 1: about 16 actions, so agent steps are about 16–24 (1.0–1.5x actions), midpoint about 20, band 20–35. Note: this straddles the 20-step boundary, so P8 = 1 is an estimate.
- P9 = 2: the fix is in the bill dialog's tap handling; every valid path that searches for the bill by name hits the bug (see Trigger invariance).

## Confidence: medium
The maintainer confirmed the cause and the fix is targeted (two files, in the release PR), and the before/after APKs are from the same source with the same signer. Medium, not high, because the trigger depends on the keyboard being shown while searching (see Trigger invariance), so the exact path matters, and the score is borderline (10).

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Opened a new transaction | web: did~[Nn]ew (transaction|withdrawal) | app: did~[Nn]ew transaction|[Aa]dd|^tap "\+
- Typed the description | web: did~^type "[^"]+ [0-9a-f]{8}" | app: did~^type "[^"]+ [0-9a-f]{8}"
- Typed an amount | web: did~^type "[0-9]+([.,][0-9]+)?" | app: did~^type "[0-9]+([.,][0-9]+)?"
- Chose the bill Electricity | web: did~Electricity | app: did~Electricity
- Saved the transaction | web: did~Save|Store|Submit | app: did~^tap "Save"

