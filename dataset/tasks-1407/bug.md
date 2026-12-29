# Tasks.org #1407: Loosing parent relation after copying and moving task

- Report:           https://github.com/tasks/tasks/issues/1407 (opened 2021-03-11)
- The fix:          https://github.com/tasks/tasks/pull/1964
- APK before fix:   12.7.1, versionCode 120701 (before the fix; the report names no version)
- APK after fix:    13.0.1 (see apk-after.txt)
- Server version:   Nextcloud 31.0.9
- Server API check: CalDAV of the list 'List 2' -> RELATED-TO of the tasks; the adapter's /loose
- Record from:      https://github.com/khanaldd/datasettest-parity, case tasks-1407 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The copies of the subtasks in List 2 have no RELATED-TO: they are tasks of their own.

## Steps in the app
1. Open the settings and add a CalDAV account with the address http://10.0.2.2:16060/remote.php/dav/, the user name and the password.
2. Open List 1 and make the task Test with the subtasks Test 1 and Test 2.
3. Hold the task Test and choose Copy in the menu, then OK.
4. Hold the copied task Test and choose Move, then List 2. This is where the bug acts.
5. Wait until the app has synced, and open List 2.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} (its CalDAV address is {server}/remote.php/dav/) as the user '{username}' with the password <<password>>. The two empty task lists 'List 1' and 'List 2' are there already. Then create the task 'Test' with the two subtasks 'Test 1' and 'Test 2' in 'List 1', copy the task 'Test', and move the copy to 'List 2'.

## Expected difference
Website stores: the copied subtasks in List 2 with the copied task as their parent
App (before fix) stores: the copied subtasks in List 2 without a parent

## Needs
A Nextcloud with the Tasks app and the report's two lists, both empty. The proof made the task and its subtasks itself; here they are the report's
first step and stay in the task. The app's paid services are not needed for a CalDAV account as far as the proof shows: it signed in without them.
