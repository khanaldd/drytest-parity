# Invoice Ninja #234: Problem with tasks

- Report:           https://github.com/invoiceninja/app/issues/234 (opened 2026-12-07 by Life-Saver666)
- Closed:           closed 2026-12-08; maintainer hillelcoren on 2026-12-08: "In the next release, a product picked on the **Tasks** tab stays there as an hourly line, with its rate filled in, instead of going to the Products tab."
- The fix:          commit 0ef8fcf8bb64a4883a69953b03e05c119cc4f8a0, 2026-12-07, Hillel Coren: "A product picked on an invoice's Tasks tab is an hourly line there, not a product on the other tab (invoiceninja/app#234); picking a product on a task line keeps the custom fields it has (invoiceninja/app#232); the task list has an End Date column and sort, the day the task was last worked on (invoiceninja/app#233)". Files changed include line_item_picker_*, billing_doc_items_tabs.dart and line_item.dart.
- Fixed in release: 5.1.41 (versionCode UNVERIFIED, see apk-after.txt): "Fixed: A product picked on the Tasks tab stays there as an hourly line and keeps the task's custom fields #232 #234"
- APK before fix:   5.1.40, versionCode UNVERIFIED (see apk-before.txt)
- APK after fix:    5.1.41, versionCode UNVERIFIED (see apk-after.txt)
- Server version:   Invoice Ninja 5.14.1 | source: inferred (newest server release before the report date 2026-12-07; the reporter in #231 said v5.14)
- Server API check: POST/PUT /api/v1/invoices -> line_items[].invoice_item_type_id (task line vs product line)

## Symptom on the server (one sentence)
When a product is picked on an invoice's Tasks tab, the server stores it as a product line on the Products tab with a quantity, when the app made it, and as an hourly task line with hours, when the website made it.

## Original report (quote, shortened)
"I activated the \"show tasks table\" and I can now access the task and add lines. HOWEVER, in the new app, when I add a line, either in the Product or Task tab, it is to enter a new vanilla item or task. I can't select existing preconfigured ones like \"consultation\" with a predefined rate. If Instead I choose add item, I have my list of preconfigured products and services, but selecting one will automatically add it to the product tab, even if I am in the Task tab. In the legacy app, no changes whatsoever. So the issue persists. In the web app, I can select an item from the task tab and it stays there as a task, with a distinct number of hours instead of a quantity number for items."

## Steps in the app (each step one action, from the home screen)
Enabling the Tasks tab, about 3 actions (UNVERIFIED: the exact Settings labels were not walked through; the maintainer's 2026-12-06 comment on #231 confirms the toggle exists as Settings > Task Settings > Show Tasks Table):
1. Open Settings.
2. Open Task Settings.
3. Turn on Show Tasks Table.

Making the client and the product, about 8 actions (UNVERIFIED: the exact client and product form labels were not walked through):
4. Open Clients.
5. Start a new client.
6. Type the name 'Acme {run_tag}'.
7. Save the client.
8. Open Products.
9. Start a new product.
10. Type the name 'Consultation {run_tag}' and the rate 100 (2 actions).
11. Save the product.

Making the invoice and adding the product from the Tasks tab (the report's own task), about 11 actions:
12. Open Invoices.
13. Start a new invoice.
14. Pick the client 'Acme {run_tag}'.
15. Open the Tasks tab.
16. Add a line.
17. Pick the product 'Consultation {run_tag}'.
18. Type the hours 2.
19. Save the line.
20. Save the invoice. This is where the bug acts: the picked product lands on the Products tab as a product line with a quantity, instead of staying on the Tasks tab as an hourly line.
21. Open the saved invoice.
22. Open its line items to see the line on the Products tab.

About 22 actions in all (estimate; the Settings, client and product steps are UNVERIFIED). The invoice-only path, with a client and product seeded by the server, is about 11 actions, which is why the client and product are made in the app in this entry, as in grocy-778.

## Neutral goal (the task without the symptom)
Sign in to the self-hosted Invoice Ninja server {server} with the email '{email}' and the password <<password>>. Then turn on Show Tasks Table in Settings. Create a client named 'Acme {run_tag}'. Create a product named 'Consultation {run_tag}' with rate 100. Then create a new invoice for 'Acme {run_tag}', open the Tasks tab, add 'Consultation {run_tag}' as a line with 2 hours, and save the invoice.

## What was removed from the report to make the goal neutral
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the picked product landing on the Products tab instead of staying as an hourly task line) and the reporter's comparison with the legacy app and the web app were removed. Added because the forms require them: the client name 'Acme {run_tag}', the product rate 100, and the hours 2 (the report gives no rate or hours; 2 hours differs from a quantity of 1, so the two line kinds are distinguishable in the stored data).

## Expected difference
Website stores: invoice line_items with one hourly task line for 'Consultation {run_tag}', 2 hours, rate 100.
App (before fix) stores: invoice line_items with one product line for 'Consultation {run_tag}' on the Products tab, with a quantity instead of hours.
App (after fix) stores: invoice line_items with one hourly task line for 'Consultation {run_tag}', 2 hours, rate 100.

## Why the website is right here
The reporter states the web app keeps a picked item on the Tasks tab as a task with hours, and the fix is in the app's line-item picker only, so the website stores the right value. UNVERIFIED: the exact stored field values for a task line vs a product line (invoice_item_type_id values) were not confirmed from the server docs; hand validation must read GET /api/v1/invoices after a website run and after each app run and record the two values.

## Needs
The starting state, made with the server (not by the agents): an Invoice Ninja server at 5.14.1 with its first setup done. The test account 'tester' is made by the recipe (see docker/invoiceninja-234/recipe.py; the exact account-creation path is UNVERIFIED, see below). No client, product or invoice is seeded: all are created in the app during the task.

## Trigger invariance
The bug is in the line-item picker: any path that picks a product while on the Tasks tab hits it. The report's own steps, a different entry point to the same invoice form, and the website-memory path all end at the same picker, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Total 13, P4 = 2, P9 = 2.
- P1 = 1: the invoice form is a few taps down, with labelled controls only. UNVERIFIED: the exact navigation was not walked through.
- P2 = 2: the task carries the client name, product name, rate 100, hours 2, and the Tasks tab choice, 5 or more values.
- P3 = 2: part 2 (the invoice) uses what part 1 (the client and product) created.
- P4 = 2: the bug acts at the last saving step (saving the invoice, step 20).
- P5 = 1: some shared words, 'Invoices', 'Tasks', 'Products' and 'Client' appear in both the website and the app. UNVERIFIED field-by-field: the label transfer was estimated, not checked label by label; hand validation must confirm it.
- P6 = 1: the wrong value is visible in the saved invoice (the line is on the Products tab) but easy to miss, a user may not notice the tab it landed on.
- P7 = 1: partly seeded, the server is set up before the task; the client, product and invoice are created in the app during the task.
- P8 = 1: about 22 actions, so agent steps are about 22 to 33 (1.0 to 1.5 times the actions), in the 20 to 35 band; 1 is an estimate. UNVERIFIED: the Settings, client and product steps were not walked through.
- P9 = 2: the fix is in the shared line-item picker, so every valid path that picks a product on the Tasks tab hits the bug (see Trigger invariance). Paper reasoning only; hand validation must run the three paths.

## Confidence: medium
The fix commit names #234, the release notes name #232 and #234, both APKs are on GitHub with x86_64 assets and matching SHA-256 digests, and the Docker tag exists. The open points are the exact stored type values (UNVERIFIED), the Settings/client/product step count (UNVERIFIED), the targetSdk and signer for both APKs (UNVERIFIED), and the Invoice Ninja account recipe (UNVERIFIED, see Needs and docker/invoiceninja-234/recipe.py).

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Made a product | web: did~[Nn]ew [Pp]roduct | app: did~[Nn]ew [Pp]roduct
- Opened Invoices | web: did~Invoices | app: did~Invoices
- Opened the Tasks tab | web: did~Tasks | app: did~Tasks [Tt]ab
- Opened the item picker on the Tasks tab | web: did~Add [Ii]tems?|[Aa]dd [Ll]ine | app: did~Add Items
- Saved the invoice | web: did~Save | app: did~^tap "Save"

