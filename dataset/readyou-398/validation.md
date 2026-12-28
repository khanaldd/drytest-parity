# Validation: readyou-398

Found by our own search, not in the crawl repository.

## Checked here on 2026-12-24, before the first run
- The report was read on GitHub and copied from its API: word for word the same.
- The APK with the bug was downloaded from the app's own release page; its checksum, package and version are in apk-before.txt.
- By hand on the emulator with the tool's own driver, fresh install: Fever account added, feed opened, "Mark All as Read", 7d. The app sent the time limit in milliseconds (before=1797526807196), and FreshRSS marked all seven articles as read, the three of the same day too.
- On the website "Older than one week" marked only the articles of 8 and 12 days ago.
- The app shows the name of an account field only while the cursor is in it. The tool took such a field for another one; that is fixed.
- Other than in the report: the server is FreshRSS in place of Miniflux, because Miniflux's website has no choice of an age. Both speak the Fever API that the app uses.
- Not tried: the fixed version (the tests use only the APK with the bug; the fix was read in the source).
