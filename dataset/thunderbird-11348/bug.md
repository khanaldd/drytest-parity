# Thunderbird #11348: "Edit as new mail" after send fail always sets the identity to default identity?

- Report:           https://github.com/thunderbird/thunderbird-android/issues/11348 (opened 2026-07-31)
- The fix:          commit 3ea3728, in 24.0
- APK before fix:   23.1, versionCode 32
- APK after fix:    24.0, versionCode 33 (see apk-after.txt)
- Server version:   Dovecot 2.3.21.1 with Roundcube 1.6.22
- Server API check: the From line of the messages in the folder Sent (docker/thunderbird-11348/desk.py)
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
A message of the second identity that is edited as a new message goes out from the default identity.

## Steps in the app (after connecting)
1. Set up the mailbox by hand: address, password, IMAP server and port, SMTP server and port, no security.
2. Open the account's settings, Sending mail, Manage identities.
3. Add the identity Parity Office with its address and save.
4. Go back and press Compose.
5. Choose the second identity as the sender.
6. Type the recipient, the subject and a text, and send.
7. Open the folder Sent and the message.
8. Choose Edit as new message in the menu and send it. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the mailbox '{username}' with the password <<password>>. Its folders Drafts and Sent are empty. The network stays on here: take a message that was sent in place of one that waits to be sent. Then add the second identity 'Parity Office' with the address office@example.test, send a message from it to mira@example.test with the subject 'Opening hours', open this message in the sent folder, and send it once more by editing it as a new message.

## Expected difference
Website stores: both messages from the second identity
App (before fix) stores: the second message from the default identity

## Needs
A mail server with one empty mailbox. The report turns the network off to catch the message before it is sent; here a sent message is taken, which goes through the same code.
