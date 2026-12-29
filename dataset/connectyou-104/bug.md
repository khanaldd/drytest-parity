# Connect You #104: New contacts are added to wrong Acccount

- Report:           https://github.com/you-apps/ConnectYou/issues/104 (opened 2023-03-13)
- The fix:          commit a8bbb938a4 'Fix that new contacts are added to the wrong account (closes #104)', in 2.4
- APK before fix:   2.3, versionCode 14 (the version of the report)
- APK after fix:    2.4, versionCode 15 (see apk-after.txt)
- Server version:   Nextcloud 26.0.2 with Contacts 5.3.2
- Server API check: CardDAV: the contacts of the address book (docker/connectyou-104/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity (read 2026-12-28); its whole record is in proof/

## Symptom on the server (one sentence)
A new contact for which the synced account was chosen never reaches the server.

## Steps in the app (after connecting)
1. Press + to make a contact.
2. Type a first name, a last name, a number, an e-mail address and a note.
3. Press Account type and choose the synced account.
4. Save. This is where the bug acts: the contact goes to an account that does not exist.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The address book Contacts with the contact 'Nora Field' is there already: it is the report's DAVx5 account. Use it. Then create a new contact with a first name, a last name, a phone number, an e-mail address and a note, choose the synced account for it, and save it.

## Expected difference
Website stores: the new contact in the address book Contacts
App (before fix) stores: no new contact

## Needs
A Nextcloud server with the account tester and the address book Contacts with one contact, Nora Field: the app offers only accounts that hold a contact. On the phone DAVx5 is set up before the clock starts and syncs the address book.
