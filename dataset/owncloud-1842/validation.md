# Validation: owncloud-1842

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51748669533
- With the app with the bug 'Hello' opened the link and 'Hello&World' did not, in 3 of 3 runs and when the link was there
  before; with the fixed app (3 of 3) and the website it was the other way round.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK, size and checksum are those of the proof.
- Only files: config, recipe and rule load, the compose file is valid, its images are pinned and found at their registry, and
  its ports are on 127.0.0.1.
- Rule, on made-up data: no for 'no link', 'half way: a link without a password', 'right, &', 'right, %20', 'another
  password'; yes for 'the & password', 'the %20 password'.
- The adapter's way to open a link was compared with the source of ownCloud 9.1.1 (the page's hidden field, the answer to a
  right and to a wrong password), and run against a small stand-in for the server.
- The image was looked up at the registry: it uses port 80 and has the one volume /mnt/data.

## Not checked here
- The server was never started, no page of the website was opened and the app was not run.
- Whether 'occ' is where the recipe looks for it. If not, the welcome window stays on for the website.
- The proof's script could not see the field for the password in the phone's screen reading and pressed at a fixed place.
  Whether the tool sees the field is open; without it the rule stays silent too, because it waits for that text.
- An app of 2016 (target SDK 24) on the tool's Android.
