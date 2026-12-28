# Simple Contacts #182: Editing contacts will delete/clear hidden fields instead of ignoring them

- Report:           https://github.com/SimpleMobileTools/Simple-Contacts/issues/182 (opened 2018-05-30)
- The fix:          commit 824a8d1, in 4.0.4
- APK before fix:   4.0.3, versionCode 23
- APK after fix:    4.0.4, versionCode 24 (see apk-after.txt)
- Server version:   Nextcloud 31.0.6 with Contacts 7.1.4
- Server API check: CardDAV: ORG and URL of the contact (docker/contacts-182/adapter.py)
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
Fields of a contact that the app does not show are deleted on the server when the contact is edited in the app.

## Steps in the app (after connecting)
1. Open the settings, Manage shown contact fields, and switch on Organization and Websites.
2. Go back and press + to make a contact.
3. Choose where it is stored: the synced address book.
4. Type name, number, organisation and website, and save.
5. Open the settings again and switch both fields off.
6. Open the contact, press Edit, change the number and save. This is where the bug acts; DAVx5 uploads the contact a few seconds later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty address book Contacts is there already: use it. Then create the contact 'Parity Berg' with the organisation 'Berg Timber', the website 'https://berg-timber.example' and the phone number 5550182, and after that change the phone number to 5550183.

## Expected difference
Website stores: the contact with its organisation, website and the new number
App (before fix) stores: the contact without organisation and website

## Needs
A Nextcloud server with the account tester and an empty address book. On the phone DAVx5 is set up before the clock starts.
