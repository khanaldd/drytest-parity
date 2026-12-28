# Validation: wordpress-8347

Found by our own search, not in the crawl repository.

## Checked here on 2026-12-24, before the first run
- The report was read on GitHub and copied from its API: word for word the same.
- The APK with the bug was downloaded from the app's own release page; its checksum, package and version are in apk-before.txt.
- By hand on the emulator with the tool's own driver, fresh install: signed in, new post with a title and a text, status Private, Back twice. The server held the post as a draft, and the app's list showed "Draft" too.
- With an empty site this version shows "Posts couldn't be refreshed at this time" although the server answers rightly with an empty list. The site therefore has one published post.
- Android shows its own window about old apps over this version of 2018. The tool switches that window off on the phone.
- Not tried: the fixed version (the tests use only the APK with the bug; the fix was read in the source), and the way on the website, which the website run shows.
