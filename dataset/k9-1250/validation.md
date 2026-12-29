# Validation: k9-1250

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51734402313
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| arm | after |
|---|---|
| app with the bug | the letter without the flag \Answered |
| fixed app, website | the letter with the flag \Answered |

Evidence: proof/verdict.json and proof/validation.md.

## Checked here on 2026-12-28
- The APK with the bug has the size of the proof's file; its checksum, package, version and target SDK are in apk-before.txt.
- The server starts from nothing, is reset and starts again; the inbox then holds one letter that nobody has answered.
- The rule on the live server: no at the start; no after an unrelated letter was sent; yes after an answer was sent without the flag; no once the flag was set.
- A script answered the letter in Roundcube: the flag was set, and the rule says no.

## Not checked here
- The app was not started here, and no agent has run on the app or the website.
- The tool cannot install this app as it is. Its target SDK is 22, and Android 14 and later refuse that unless adb gets --bypass-low-target-sdk-block; the tool runs a plain "adb install -r". This was read in the tool's code, not tried. The proof also installed with -g, because Android otherwise shows a permission review before the app.
- Dovecot is 2.3.21.1 as in the other K-9 bugs here.
