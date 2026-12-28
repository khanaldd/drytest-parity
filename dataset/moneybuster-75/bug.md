# MoneyBuster #75: New bill - comment lost (v0.1.12)

- Report:           https://gitlab.com/eneiluj/moneybuster/-/work_items/75
- Closed:           2021-10-03, fixed by https://gitlab.com/eneiluj/moneybuster/-/commit/92181eb20259792b03a6303fd0d54845243fa2d4 (committed 2021-10-03; "refs #75 fix comment when adding bill", changes EditBillFragment.java and VersatileProjectSyncClient.java)
- Fixed in release: 0.1.14, versionCode 34 (tag v0.1.14 of 2021-10-05; the tags containing the fix are v0.1.14 and later, https://gitlab.com/eneiluj/moneybuster/-/tags/v0.1.14)
- Introduced in:    UNVERIFIED (the comment feature was new around 0.1.12, per the reporter's thanks)
- APK before fix:   0.1.12, versionCode 32, net.eneiluj.moneybuster_32.apk, https://f-droid.org/archive/net.eneiluj.moneybuster_32.apk, sha256 1c6a1635620c46e49ff6af23ed92ebfe8cfc3d1e348387bcb20791ca2e0b44c8
- APK after fix:    0.1.14, versionCode 34, net.eneiluj.moneybuster_34.apk, https://f-droid.org/archive/net.eneiluj.moneybuster_34.apk, sha256 e336b0d469481a2d3da197b9f0c788c1dc7538203852ec2108299556fce82cb8
- Server version:   Nextcloud 22.1.1 (released 2021-08-27, https://github.com/nextcloud/server/releases/tag/v22.1.1; Docker tag nextcloud:22.1.1 exists) with Cospend 1.3.7 (released 2021-06-20, https://github.com/julien-nc/cospend-nc/releases/tag/v1.3.7) | source: reported (Cospend version "Cospend 1.3.7" in the report; the Nextcloud version is inferred as the newest release before the report date 2021-10-03)
- Server API check: GET /index.php/apps/cospend/api/projects/{projectid}/{password}/bills -> the new bill's "comment" (routes in https://github.com/julien-nc/cospend-nc/blob/v1.3.7/appinfo/routes.php)
- Why this bug and not the app's others: it names both app and server-app versions, the reporter checked the result in the web interface, the symptom is one field, and the fix commit references the issue.

## Symptom on the server (one sentence, what is stored wrongly)
A new bill created in the app with a comment is stored without the comment (empty comment), while editing an existing bill keeps it.

## Original report (the symptom as the reporter wrote it; quote, shortened)
"When adding a new bill along with a comment at the same time the bill is saved but the comment is lost. When changing an existing bill [...] the comment is kept. The results [...] [are] also cross checked in Cospend web interface."

## Steps (from the report or the fix, each step one action)
1. Open the Cospend project in the app.
2. Start a new bill.
3. Enter what, amount, payer and owers.
4. Enter a comment.
5. Save the bill.

## Neutral goal (see section 7): the task WITHOUT the symptom
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then create a new Cospend project named 'Trip {run_tag}' with the members 'Alice' and 'Bob' (if a password for the project is asked for, use the same password). Then add a bill 'Pizza' of 30.00 paid by 'Alice' for 'Alice' and 'Bob' to that project, with the comment 'Friday dinner'.

Since 2026-12-07 the task starts blank (a reset server, a signed-out website, the app's data wiped): the agent signs
in and creates the project and its members itself, as a user would before the step of the report (the new bill).

## What was removed from the report to make the goal neutral
"the comment is lost", the contrast with editing an existing bill, and the web cross-check.

## Expected difference
Website stores: bill 'Pizza' with comment = 'Friday dinner'      App (before fix) stores: bill 'Pizza' with comment = '' (empty)

## Why the website is right here
The reporter checked the stored result in the Cospend web interface, where comments entered with a bill are kept (https://gitlab.com/eneiluj/moneybuster/-/work_items/75); the fix changes only the app's bill form and sync client (https://gitlab.com/eneiluj/moneybuster/-/commit/92181eb20259792b03a6303fd0d54845243fa2d4). The web form storing the comment on 1.3.7: UNVERIFIED by a test.

## Triggerable in one journey?  yes (one new bill with a comment)
## Needs: nothing made beforehand (blank, 2026-12-07; until then a Cospend project 'Seed project' with members
'Alice' and 'Bob', added to the app)
## Confidence: high (versions named, web interface cross-checked by the reporter, targeted app fix the same day)
