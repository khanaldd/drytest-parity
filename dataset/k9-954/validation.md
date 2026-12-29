# Validation: k9-954

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51741091874
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| arm | after |
|---|---|
| app with the bug | the draft without its attachment, about 947 bytes |
| fixed app, website | the draft with its attachment, about 164.6 KB |

Evidence: proof/verdict.json and proof/validation.md.

## Checked here on 2026-12-28
- The APK with the bug has the size of the proof's file; its checksum, package, version and target SDK are in apk-before.txt.
- The server starts from nothing, is reset and starts again; Drafts then holds one draft of 164885 bytes with one attachment.
- The rule on the live server: no at the start; no with a second draft without an attachment beside it; yes after the draft was stored again over IMAP without its attachment.
- A script edited and saved the draft in Roundcube: the attachment stayed, and the rule says no.

## Not checked here
- The app was not started here, and no agent has run on the app or the website.
- Dovecot is 2.3.21.1 as in the other K-9 bugs here; the proof used 2.4.5.
