# K-9 Mail #1250: Reply flag is not set anymore when replying to a mail

- Report:           https://github.com/thunderbird/thunderbird-android/issues/1250 (opened 2016-04-02 by msebald)
- The fix:          commit 51b310c6e7 (pull request #1262), in 5.109
- APK before fix:   5.108, versionCode 23080
- APK after fix:    5.109, versionCode 23090 (see apk-after.txt)
- Server version:   Dovecot 2.3.21.1, Roundcube 1.6.22
- Server API check: IMAP, the letter in the inbox -> its flag \Answered
- Record from:      https://github.com/khanaldd/datasettest-parity, the proof is in proof/ (read 2026-12-28)

## Symptom on the server (one sentence)
After an answer was sent from the app, the letter it answers does not have the flag "answered" on the server.

## Steps in the app (after connecting)
1. Open the inbox.
2. Open the letter.
3. Choose to answer it.
4. Type the text.
5. Send. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the mailbox '{username}' with the password <<password>>. One letter is in the inbox already: use it. Then open the letter 'Opening hours' in the inbox, answer it with the text 'The page is harbour-museum.example' and send the answer.

## Expected difference
Website stores: the letter with the flag \Answered
App (before fix) stores: the letter without this flag, though the answer was sent

## Needs
The mailbox tester@example.test with one letter in its inbox, 'Opening hours' from Mira Holm, not answered.
