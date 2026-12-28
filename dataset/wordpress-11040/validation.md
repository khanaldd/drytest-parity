# Validation: wordpress-11040

Found by our own search, not in the crawl repository.

## Checked here on 2026-12-24, before the first run
- The report was read on GitHub and copied from its API: word for word the same.
- The APK with the bug was downloaded from the app's own release page; its checksum, package and version are in apk-before.txt.
- By hand on the emulator with the tool's own driver, fresh install: signed in, the post opened, slug hull-repair-2020 typed, updated. The server counted the update, and the post still had the slug boat-repair-diary.
- The cause is in the report's own comments: the slug was never sent to a self-hosted site.
- Not tried: the fixed version (the tests use only the APK with the bug; the fix was read in the source), and the way on the website, which the website run shows.
