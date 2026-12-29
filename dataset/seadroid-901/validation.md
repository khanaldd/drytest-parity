# Validation: seadroid-901

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51726168449
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (sharing the folder instead of the file) was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no link | one link, another one than after the first sharing |
| fixed-1 to fixed-3 | no link | one link, the same |
| second-route | no link | one link, another one |
| website | no link | one link, the same |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The configuration loads, Docker Compose accepts the compose file, and the rule is a valid one. No server was started here.
- At the start, with one link, and with the same link after the second sharing the rule says no; also when a second link stands beside the first, when a link is only removed, and when another file gets a link. With the first link gone and another one there: yes. This was tested through the adapter's own code with made-up answers.
- The adapter looks every two seconds: a first link that lives for less than that would not be seen.
- Not checked: the task in the app and on the website, by hand or by an agent, and the names of the controls; the account and the folder over the recipe on a real server; the storage and notification permissions on Android 37 (both are granted beforehand).
