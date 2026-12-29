# Vikunja app #29: Select all and then delete keeps the description

- Report:           https://github.com/go-vikunja/app/issues/29 (opened 2026-12-19)
- The fix:          https://github.com/go-vikunja/app/pull/32, in 1.0.0-beta.3
- APK before fix:   1.0.0-beta.2, versionCode 1000002 (the version of the report)
- APK after fix:    1.0.0-beta.3 (see apk-after.txt)
- Server version:   Vikunja 2.9.1
- Server API check: GET /api/v1/tasks -> description
- Record from:      https://github.com/khanaldd/datasettest-parity, case vikunja-app-29 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
After all text of the description was selected and deleted with the keyboard's delete key, the stored description still has the list, and one empty paragraph more.

## Steps in the app
1. Type the server's address http://10.0.2.2:16050 and press Continue, then Connect (no encryption) and Continue to sign-in.
2. Type the user name and the password on the sign-in page and press Login.
3. Open Projects, then Inbox, and press New task.
4. Type a title and press Add.
5. Open the task and press Edit, then Description.
6. Press Bulleted list and type an entry.
7. Press Save in the description, then Save in the task.
8. Open the task and its description again.
9. Hold the text and press Select all.
10. Press the delete key of the keyboard on the screen. This is where the bug acts.
11. Press Save in the description, then Save in the task.

## Neutral goal (the task without the symptom)
Sign in to the Vikunja server {server} as the user '{username}' with the password <<password>>. The project 'Inbox' is empty. Then make a task with a description that is a bulleted list with one entry and save it. After that, open the task and its description again, select all of the text, delete it and save.

## Expected difference
Website stores: an empty description (<p></p>)
App (before fix) stores: the list as before and one more empty paragraph after it

## Needs
A Vikunja server with the account tester and its empty project Inbox. No task.
The bug depends on the keyboard: only Android's own (AOSP) keyboard on the screen deletes a selection by editing the page. A Backspace key event is not
affected (the fix's own text says so), and it is the only delete that our tool can send; see validation.md.
