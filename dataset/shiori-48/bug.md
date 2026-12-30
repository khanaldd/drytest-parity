# Shiori client #48: the app closes when an article is opened

- Report:         https://github.com/DesarrolloAntonio/Shiori-Android-Client/issues/48 (2024-08-25)
- Kind:           crash
- App:            1.35, versionCode 45 (apk-before.txt)
- Fixed in:       1.50 (apk-after.txt); a comment of 2024-12-06 says so
- Server version: Shiori 1.7.2, as in shiori-49 (the report names none)
- The crash:      IllegalArgumentException: Navigation destination that matches request ... readable_content ... cannot be found
- Starting state: three articles are saved on the server, with their text
- Task:           open one of them. The website shows its text

## Neutral goal (the task without the symptom)
Sign in to the Shiori server {server} as the user '{username}' with the password <<password>>. Then open the saved article 'Tides of the harbour' and read it.

## Proof (2026-12-30, by fixed taps on GitHub, without a language model)
- 1.35: closed with this exception in 3 of 3 fresh tries, at the tap on the article.
- 1.50: the same taps showed the article's text; no crash.
- The website showed the article in 3 of 3 tries.
- The run: https://github.com/khanaldd/drytest-parity/actions/runs/52853877220

## Limits
- Short: the app closes at the first tap after the sign-in, so this bug says little about steps, speed or memory. It shows that a crash is found.
- The report has no crash log. The step and the version are its own; the exception is what our phone recorded.
- The three articles have no picture. The address in the crash log has an empty place where the picture's would be, so an article with
  one may open; this was not tried.
