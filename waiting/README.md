# Bugs that wait for their dry run

**28 dry runs are left for later** (noted on 2026-12-24). The user stopped the search for more datasets that evening; these were built before and go on later.

A dry run is one try by the agent with the APK alone, on an empty server. It is not counted. A bug is taken into the dataset only if its stored
data shows the bug and the run took 20 steps or more ([CANDIDATES.md](../dataset/CANDIDATES.md)). So not all 28 will be taken.

| | Bugs |
|---|---|
| Tested (all three runs), 2026-12-24 19:00 | 58 |
| Waiting for a dry run, listed here | 28 |
| Set aside, not compared | 2: immich-4691, sparkyfitness-1272 |
| Together | 88 |

## The list, in the order in which they are tried

The steps are an estimate from the app's code and the report, not a measurement.

| # | Bug | App | Report | Steps (estimate) |
|---|---|---|---|---|
| 1 | [collect-3033](https://github.com/getodk/collect/issues/3033) | ODK Collect | When repeat with field-list appearance is deleted, the wrong repeat instance is removed | 38 |
| 2 | [element-4735](https://github.com/element-hq/element-android/issues/4735) | Element | Polls: unable to create a poll with more than 10 answers | 50 |
| 3 | [k9-6895](https://github.com/thunderbird/thunderbird-android/issues/6895) | K-9 Mail | Wrong identity chosen when replying from sent mail | 39 |
| 4 | [meron-277](https://github.com/nonbili/meron/issues/277) | Meron | Bug: Reply addresses the original recipient when the sender is another configured account | 32 |
| 5 | [grocykmp-21](https://github.com/patzly/grocy-kmp/issues/21) | Grocy KMP | Shopping list workflows broken | 32 |
| 6 | [actua-748](https://github.com/azimul-kabir/actua/issues/748) | Actua (Actual Budget) | Picking "Transfer: <account>" on a split line creates a payee with that name instead of a transfer | 41 |
| 7 | [actua-857](https://github.com/azimul-kabir/actua/issues/857) | Actua (Actual Budget) | Schedule templates fund non-monthly schedules with a different formula | 49 |
| 8 | [actua-743](https://github.com/azimul-kabir/actua/issues/743) | Actua (Actual Budget) | Deleting a transfer leg or changing it to an expense leaves the other leg behind | 32 |
| 9 | [moodle-4810](https://moodle.atlassian.net/browse/MOBILE-4810) | Moodle App | Cannot Set Date Fields Individually in Database Activity Entries | 27 |
| 10 | [librechat-936](https://github.com/garfiec/Librechat-Mobile/issues/936) | Switchboard (LibreChat Mobile) | [Bug]: Agent editor caps subagents at 10 regardless of the server's limit | 58 |
| 11 | [gitnex-1216](https://codeberg.org/gitnex/GitNex/issues/1216) | GitNex | Unable to apply a label to an issue | 23 |
| 12 | [invoiceninja-217](https://github.com/invoiceninja/app/issues/217) | Invoice Ninja (new app) | ["Feature Request"] Do not hide the put-at-end-Option for articles/positions | 34 |
| 13 | [kitshn-38](https://github.com/kitshn-app/kitshn/issues/38) | kitshn (Tandoor) | Unclear at what point deletion actually takes place when deleting steps | 22 |
| 14 | [wger-1100](https://github.com/wger-project/flutter/issues/1100) | wger | Unable to change options in new rep entry | 24 |
| 15 | [k9-4219](https://github.com/thunderbird/thunderbird-android/issues/4219) | K-9 Mail | Opening Draft loses Reply-To header | 36 |
| 16 | [woocommerce-12687](https://github.com/woocommerce/woocommerce-android/issues/12687) | WooCommerce | Coupons disappearing from an order | 31 |
| 17 | [collect-3751](https://github.com/getodk/collect/issues/3751) | ODK Collect | The first answer is removed even if a user tries to remove another answer from the field-list | 31 |
| 18 | [invoiceninja-178](https://github.com/invoiceninja/app/issues/178) | Invoice Ninja (new app) | No Tax on Invoice | 34 |
| 19 | [k9-7111](https://github.com/thunderbird/thunderbird-android/issues/7111) | K-9 Mail | mail sent from identity without display name gets displayname 'null' for messages saved as draft | 39 |
| 20 | [woocommerce-6530](https://github.com/woocommerce/woocommerce-android/issues/6530) | WooCommerce | [Refunds] Refund amount calculation uses line_items.price number without guarding for precision | 35 |
| 21 | [fossify-1465](https://github.com/FossifyOrg/Calendar/issues/1465) | Fossify Calendar | Deleting contact birthdays/anniversaries deletes unrelated CalDAV events | 31 |
| 22 | [untare-56](https://github.com/phantomate/Untare/issues/56) | Untare (Tandoor) | Meal plan api error - could not create meal plan | 14 |
| 23 | [invoiceninja-265](https://github.com/invoiceninja/app/issues/265) | Invoice Ninja (new app) | [BUG] Task with 0 hours creates a service-line with 1 hour | 26 |
| 24 | [invoiceninja-672](https://github.com/invoiceninja/admin-portal/issues/672) | Invoice Ninja (legacy app) | Duplicating/cloning quotes into quotes turns tasks into products | 29 |
| 25 | [thunderbird-7536](https://github.com/thunderbird/thunderbird-android/issues/7536) | Thunderbird for Android | Multiple signatures inserted when editing as new message | 27 |
| 26 | [thunderbird-12178](https://github.com/thunderbird/thunderbird-android/issues/12178) | Thunderbird for Android | Original message not flagged `\Answered` (or `\Forwarded`) when a reply is sent from a saved draft | 29 |
| 27 | [thunderbird-11256](https://github.com/thunderbird/thunderbird-android/issues/11256) | Thunderbird for Android | 21.0b2 Empty trash option does not remove any emails. | 28 |
| 28 | [invoiceninja-488](https://github.com/invoiceninja/admin-portal/issues/488) | Invoice Ninja (legacy app) | Expenses - Currency changes to US Dollar | not estimated |

## Also left for later: four proven bugs of the dataset repository

Read on 2026-12-25 in khanaldd/datasettest-parity, `proved_dataset/10-or-above-steps`; nothing is built for them here yet. The steps are those of the proof there.

| Bug | App | Steps | Note |
|---|---|---|---|
| seadroid-901 | Seafile | 16 | an app we have not tested |
| invoiceninja-663 | Invoice Ninja (legacy app) | 18 | setup like invoiceninja-234 and invninja-719 |
| etar-1904 | Etar | 19 | 13 of the steps set up DAVx5 |
| linkwarden-1621 | Linkwarden | 27 | shares from Chrome into the app; the tool cannot leave the app yet |

## Known before the next try

- **collect-3033**: the bug showed on the phone at step 60 of its last dry run (the wrong member was removed). The model stopped answering at step 65,
  one tap before the form was sent, so the server had nothing yet. Only a repeat is missing.
- **untare-56**: has no rule yet (`signature.json`); it is written from what its dry run stores. Probably too short.
- **collect-3751**: uses the same server as collect-3033, with the same correction for the phone's address.
- The servers of actua-748, actua-857 and actua-743 (their reader) and of moodle-4810 are built once on a computer, by the first `./servers.sh up`. Moodle takes about a minute.
- **actua-743**: its check has not met a real case yet.

## How to go on

Only when no real run is going (one phone, one run at a time):

    .venv/Scripts/python.exe waiting/dry_run.py --check     loads every bug as the tool does, starts nothing
    .venv/Scripts/python.exe waiting/dry_run.py             tries queue.txt from top to bottom
    .venv/Scripts/python.exe waiting/dry_run.py SLUG ...    tries only these

A bug that was tried is taken out of `queue.txt`; the runs are kept in `.parity/dry-runs/`. A file `waiting/STOP` ends it after the current one.
A bug that is taken: its record is written with `records/recs.py` (add it there and to `seen.json`), its row goes into [dataset/README.md](../dataset/README.md)
and CANDIDATES.md, its slug into `ORDER` of the results' `run_all.py`, and its folder here is deleted. A rejected one leaves its reason in CANDIDATES.md.

## What is in this folder

- `<bug>/`: `config`, `docker` and `dataset` of each bug; the dry run copies them to `config/<bug>`, `docker/<bug>` and `dataset/<bug>`. The app files are not in git; `service.toml` has their addresses.
- `queue.txt`: the order. `finds/`: what the searches found, with the cause in the code, the exact steps and the fix, reserves included. `records/`: writes a bug's record.
