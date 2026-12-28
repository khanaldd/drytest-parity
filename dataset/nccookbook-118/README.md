# Nextcloud Cookbook (Flutter app) #118: NoSuchMethodError: addAll

- Report: https://github.com/Teifun2/nextcloud-cookbook-flutter/issues/118 (opened 2022-03-27 by nicofrand)
- The fix: 0.7.6 (versionCode 21): "- Bugfixes" (fastlane changelog 21.txt, the same as the GitHub release note "- Bugfixes / - Markdown Support in Description field / - Category Autocomplete")
- App before the fix: 0.7.5, versionCode 20, the last release before the fix and the F-Droid build of the report's date ("I installed the latest version from Fdroid") (see apk-before.txt)
- Server: Nextcloud 23.0.3 with Cookbook 0.9.10 | source: inferred (newest Nextcloud release before the report date: v23.0.3, GitHub release published 2022-03-24; newest Cookbook release then: v0.9.10, 2022-03-04)
- Symptom on the server: A recipe filled in by hand in the app (name, description, category, servings, three times, ingredients and
instructions) is never stored: the app shows an error ("NoSuchMethodError: addAll" in the report's title) and sends
no request, so GET /api/recipes lists no such recipe; the website stores the recipe with every field.

Word for word: [bug-report.txt](bug-report.txt). The journey line by line: [journey.txt](journey.txt). The bug
record: [bug.md](bug.md).

## The task (the same for every test, word for word)

> BUG REPORT (from a user of this application, as the user wrote it)

NoSuchMethodError: addAll

Hi! Thanks for the app! I met a bug when creating a recipe:

**Description**
I cannot create a recipe manually. I installed the latest version from Fdroid.

**Reproduction**
Steps to reproduce the behavior:
1. Click the + button to create the recipe
2. Fill the inputs (at least title, duration, ingredients, steps)

**Expected behavior**
The recipe is created.

**Actual behavior**
An error is thrown and displayed.

**Screenshots**
![Screenshot_2022-03-27-14-19-09-868_com nextcloud_cookbook_flutter](https://user-images.githubusercontent.com/3419050/160281288-20db5709-7e0a-49a3-901c-43a86fb2b010.jpg)

TEST NOTES: reproduce what the report describes. Where it gives no value, use a short ordinary one of your own. End the name of anything you create with the code 54e461bd.

## Everything in one table

Each cell with a step: the step number, and in brackets the time since step 1 (minutes:seconds).

| | Website | APK alone | APK with website memory |
|---|---|---|---|
| **What the agent got** | the task | the task | the task + the website handoff (25 lines at step 1) |
| **Checkpoints of the task** |  |  |  |
| 1. Signed in | step 2 (0:04) | step 3 (0:23) | step 3 (0:22) |
| 2. Opened the new-recipe form | step 5 (0:25) | step 5 (0:49) | step 5 (0:44) |
| 3. Typed the recipe's name | step 6 (0:29) | never | step 6 (0:52) |
| 4. Set the category | never | never | never |
| 5. Set the servings | never | never | never |
| 6. Set the preparation time | step 7 (0:33) | never | step 7 (1:02) |
| 7. Added the last ingredient | never | never | never |
| 8. Added the last instruction | never | never | never |
| 9. Saved the recipe | step 12 (0:57) | step 22 (3:59) | step 16 (2:39) |
| **How it ended** | **succeeded** at step 13 (1:03) | **succeeded** at step 31 (5:45) | **succeeded** at step 25 (4:37) |
| **Totals** |  |  |  |
| Steps used (limit 100) | 13 | 31 | 25 |
| LLM calls (one per step) | 13 | 31 | 25 |
| Tokens sent to the LLM | 31,165 | 73,845 | 68,077 |
| Tokens received from the LLM | 617 | 1,554 | 1,263 |
| Tokens sent per step, on average | 2,397 | 2,382 | 2,723 |
| **Result** |  |  |  |
| Saved on the server | recipes: name="Pancakes {run_tag}", description="", recipeCategory="", recipeYield=1, prepTime="PT0H10M", cookTime="", totalTime="", recipeIngredient=["200 g flour"], recipeInstructions=["Mix flour and cook pancakes."] | recipes: nothing | recipes: nothing |
| Tool's verdict | the reference | STATE_MISMATCH: recipes: data.length: reference=1 target=0 | STATE_MISMATCH: recipes: data.length: reference=1 target=0 |
| Stored compared with the website (finished or not) | (reference) | missing entries | missing entries |
| Reported bug signature matched? | (reference) | yes | yes |

"Saved on the server" is what the tool read from the server's API after the run, not from the screen.
Tokens and times count the journey only, not the sign-in before it. One run per test.

## Where to see each test

| | Website | APK alone | APK with website memory |
|---|---|---|---|
| Run folder | results/nccookbook-118/runs/run3 | results/nccookbook-118/runs/run2 | results/nccookbook-118/runs/run4 |
| Screenshots, every step | [2-website/](tests/screenshots/2-website/) | [1-apk-alone/](tests/screenshots/1-apk-alone/) | [3-apk-with-memory/](tests/screenshots/3-apk-with-memory/) |
| Recording (tests/recordings/, not in git) | `2-website.webm` | `1-apk-alone-part*.mp4` | `3-apk-with-memory-part*.mp4` |
| Log | [1-website-run-log.txt](logs/2-website-memory-apk/1-website-run-log.txt) | [run-log.txt](logs/1-apk-alone/run-log.txt) | [2-apk-with-memory-run-log.txt](logs/2-website-memory-apk/2-apk-with-memory-run-log.txt) |
| Steps, one entry each | [1-website-steps.txt](logs/2-website-memory-apk/1-website-steps.txt) | [steps.txt](logs/1-apk-alone/steps.txt) | [2-apk-with-memory-steps.txt](logs/2-website-memory-apk/2-apk-with-memory-steps.txt) |
| What the agent was given | the task | the task | the task + [the memory](memory/what-the-apk-agent-gets.txt) |

## What is in this folder

```text
README.md            this page (written by scripts/make_bug_folder.py from the three runs)
bug.md               the bug record: report, fix, versions, symptom, neutral goal, checkpoints
bug-report.txt       the report and its comments, word for word
journey.txt          the task, the app path line by line, the website path, what is passed to the app
app.txt              the app, the server, the API, the account
apk-before.txt       the APK with the bug (version, SHA-256, link); apk-after.txt the fixed one
apk/                 the APK used (not in git) and apk.txt
llm-prompt/          the LLM's fixed instructions (the same for every test) and step 1's prompt of each test
memory/              what the website did, and exactly what the APK agent was given
logs/                1-apk-alone/ and 2-website-memory-apk/: the run logs and one entry per step
tests/               recordings/ (not in git) and screenshots/: every step, annotated
summary.json         the numbers of the three runs
```

## Journey cost

| Run | Steps | Input + output tokens | Elapsed seconds |
|---|---:|---:|---:|
| APK alone | 31 | 75399 | 368.00 |
| Website | 13 | 31782 | 81.00 |
| APK with website memory | 25 | 69340 | 299.00 |

First sampled match to the reported bug signature after the required action:

- alone: step 22, 270.71 seconds
- memory: step 16, 189.77 seconds
