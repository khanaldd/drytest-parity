# jtx Board #1583: [BUG] When duplicating a task that is linked to a parent, the parent link is unset

- Report:           https://github.com/TechbeeAT/jtxBoard/issues/1583 (opened 2024-10-11)
- The fix:          commit f8e7dd517913, in 2.10.01
- APK before fix:   2.09.01.ose, versionCode 209010003 (the version of the report)
- APK after fix:    2.10.01.ose, versionCode 210010011 (see apk-after.txt)
- Server version:   Nextcloud 31.0.4 with Tasks 0.18.1
- Server API check: CalDAV: the RELATED-TO of the copy (docker/jtx-1583/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/above-15-steps/jtx-1583 (read 2026-12-24)

## Symptom on the server (one sentence)
The copy of a task that has a parent is stored without the parent.

## Steps in the app (after connecting)
1. Open Tasks and press Add Task.
2. Choose the collection parity1583 in place of Local, which is the one a new task gets.
3. Type the title Parity umbrella and save.
4. On its page type the subtask Parity child 1583 and add it.
5. Open the subtask.
6. Press Create copy and choose Copy as Todo.
7. Change the description and save. This is where the bug acts; DAVx5 uploads the copy a few seconds later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty task list parity1583 is there already: use it, and never make a list of your own. Then create the task 'Parity umbrella' and the task 'Parity child 1583' as its subtask, duplicate 'Parity child 1583', and give the copy the description 'Copy edited 1583'.

## Expected difference
Website stores: the copy with the parent Parity umbrella, like the original
App (before fix) stores: the copy without a parent

## Needs
A Nextcloud server with the account tester and the empty task list parity1583. On the phone DAVx5 is set up before the clock starts: 4.4.3.2, as in the
proof, because DAVx5 4.5.9 calls this jtx Board too old.
