# Validation: shiori-53

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51812593243
- The app with the bug stored the address as title in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website
  'Example Domain'.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK and size were read from the file.
- Only files: config, recipe and rule load, the compose file is valid, its images are pinned and found at their registry, and
  its ports are on 127.0.0.1.
- Rule, on made-up data: no for 'no bookmark', 'right', 'half way: page not read yet'; yes for 'as in the proof'.
- The proof names no checksum for this APK; the size is the one of the proof.
- The app's source at this version sends the address as title when the sharing app gives none; the server's source at 1.8.0
  keeps a title that was sent.

## Not checked here
- The server was never started, no page of the website was opened and the app was not run.

## Not runnable yet: what the tool lacks for the app
1. `config/shiori-53/service.toml` cannot name a second app for the phone; only the Nextcloud app has a setting. The proof used Firefox 162.0.2 (https://archive.mozilla.org/pub/fenix/releases/162.0.2/android/fenix-162.0.2-android-x86_64/fenix-162.0.2.multi.android-x86_64.apk, 144650335 bytes, SHA-256 a7f496ad3bef9f7be8affc843010ce5ff9c1ba64161637116ab0b40b3bbda3d7).
2. `src/parity/drivers/android.py`, `_check_owner`: any app in front other than the tested one ends the run. It would have to allow Firefox and the share sheet (com.android.intentresolver) for a site that asks for it.
3. The agent has no action to open another app or to go to the home screen.
4. `src/parity/prompts.py` tells the agent to stay in this application.
5. Firefox shows its own first pages after a fresh install; nothing gets past them before the clock starts.
