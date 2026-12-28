# jtx Board #1815: task(s) moving between collections don't save creation date

- Report:           https://github.com/TechbeeAT/jtxBoard/issues/1815 (opened 2025-04-21 by itsbrody)
- The fix:          commit d99fbfbd6be7 'preserve creation date when moving entries to another collection' (pull request 1819), in 2.11.03
- APK before fix:   2.11.01.ose, versionCode 211010007
- APK after fix:    2.11.03.ose, versionCode 211030007 (see apk-after.txt)
- Server version:   Nextcloud 31.0.4 with Tasks 0.16.1
- Server API check: CalDAV: the task's CREATED in the list it was moved to (docker/jtx-1815/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/jtx-1815 (read 2026-12-23)

## Symptom on the server (one sentence)
The moved task has the moment of the move as its creation date.

## Steps in the app (after connecting)
1. Open Tasks.
2. Open the task 'Parity seed task 1815'.
3. Tap Edit.
4. Tap the collection parity-src.
5. Choose parity-dst.
6. Save. This is where the bug acts; DAVx5 uploads the change about half a minute later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The task lists parity-src and parity-dst are there already, and parity-src holds the task 'Parity seed task 1815': use them, and never make lists of your own. Then move the task 'Parity seed task 1815' from the list parity-src to the list parity-dst.

## Expected difference
Website stores: CREATED 20200101T000000Z, as before the move
App (before fix) stores: CREATED is the moment of the move

## Needs
A Nextcloud server with the account tester, the task lists parity-src and parity-dst, and in parity-src the task 'Parity seed task 1815', created on 2020-01-01. On the phone DAVx5 is set up before the clock starts.
