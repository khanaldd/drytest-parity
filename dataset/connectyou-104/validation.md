# Validation: connectyou-104

## Proof from the proving repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51752287182
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | what the server held after it |
|---|---|
| buggy-1 to buggy-3 | no new contact |
| fixed-1 to fixed-3 | Connect104, 5550104104, parity104@example.com, 104 Parity Street, Note 104 |
| second-route | no new contact |
| website | Connect104, 5550104104, parity104@example.com, 104 Parity Street, Note 104 |

Evidence: proof/ (validation.md, verdict.json, evidence/).

## Checked here on 2026-12-28
- The APK with the bug: size, SHA-256, package and version (aapt2) are those in apk-before.txt.
- Offline only: the configuration, the rule and the compose file load. The rule was tried on CardDAV answers written by hand, read by this folder's adapter and the tool's own reading of a probe: with the account chosen, the contact saved and nothing new on the server the rule says yes, with a new contact in the address book no. The steps in the app were made up for this check.

## Not checked
- No run on the emulator and no website run was made: nobody has yet seen the bug with this configuration.
- The server was never tested: the recipe (the add-on, what is made at the start), the sign-in page and the probes on a real server are untried.
- The rule is true from the moment of the save on. DAVx5 needs some time to upload, so in the app WITH the fix it would be true too until the contact arrives. With the buggy app the contact never comes, but the run is ended before that is known.
- The rule knows the save by a button without a label. Another button without a label, pressed after the account was chosen, would count as the save.
- The rule finds the account by '(tester)' in its row of the list. DAVx5 4.5.9 called the address book 'Contacts (tester) #2' in earlier runs with another app, and the proof saw such a row in this app; with this account it was not seen here.
- The proof used DAVx5 4.4.3.2; here it is 4.5.9, as in contacts-182.
