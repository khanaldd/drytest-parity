# Validation: vikunja-app-29

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51775022591
- With the app with the bug the text stayed in 3 of 3 runs and on a second way, with the fixed app and the website it was gone.
  The delete key was tapped on Android's own (AOSP) keyboard.

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK and size are those of the proof.
- Offline: the config loads, the rule parses, and it says yes to the list with one more empty paragraph, no to the list as first
  saved, to an emptied description and to the start.

## Not checked here
- The server was never started: not the account, not the probes, not the website, not nginx.conf (it takes the phone's address
  out of the page, because a browser on this computer cannot reach it).
- No run of the app. With our tool as it is the bug is not expected to show: it needs a tap on the delete key of the AOSP
  keyboard, and the tool can only send a Backspace key event, which the fix's own text calls not affected. The one system image
  installed here is a Google Play image; which keyboard it has was not looked at.
