# Validation: wordpress-18123

Found by our own search, not in the crawl repository.

## Checked here on 2026-12-24, before the first run
- The report was read on GitHub and copied from its API: word for word the same.
- The APK with the bug was downloaded from the app's own release page; its checksum, package and version are in apk-before.txt.
- By hand on the emulator with the tool's own driver, fresh install: signed in, page Test Page 1 made and published (server: address test-page-1), title changed to Testing Permalinks and updated. The server then held the page at testing-permalinks. A trial with a page made on the server first gave the same.
- The cause, read in the source (PostXMLRPCClient): the address is taken from post_name, and for pages it is then replaced by wp_slug, which the server does not send. The app therefore sends an empty address, and WordPress makes a new one from the title. The fix keeps post_name when wp_slug is empty.
- The report was closed in 2023 because it did not show in 23.7 on the maintainer's site. The faulty lines were still in the source of 26.4, and the fix names self-hosted sites.
- The report was made with 21.8. Versions 16.0 and 19.0 refused a site without https when tried, so 14.5 is used: it has the same lines and signs in.
- Not tried: the fixed version (the tests use only the APK with the bug; the fix was read in the source), and the way on the website, which the website run shows.
