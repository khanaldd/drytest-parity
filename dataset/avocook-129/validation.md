# Validation: avocook-129

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51750221600
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | one ingredient, one line | one ingredient, one line |
| fixed-1 to fixed-3 | the same | second ingredient and second line stored |
| second-route | the same | one ingredient, one line |
| website | the same | second ingredient and second line stored |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28 (offline: no server, no app and no website was started)
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it.
- The rule on data shaped like Cookbook's answer, with the tool's own reading of the probe: yes for the recipe without the second ingredient after all three steps; no for the recipe with it, for the empty start, after the first save, and while the edit is not saved.
- The app's source at 5.0.0 (read on GitHub, in a summary): the editor takes the recipe's stored values again whenever the app's list was synchronised, which happens after every save, every 60 seconds and when the app comes to the front. The loss therefore needs a synchronisation between the first change and the save.

## Not checked
- The server's start with this recipe, the probes on a running server, the app's first screen, and the task by hand or by an agent, in the app and on the website.
- In the proof the recipe was already on the server; here the agent makes it, as the report says.
- An agent that sees the loss and stops without saving is not counted, because an unsaved recipe looks the same on the server in a correct app. The sign-in text therefore says to save at the end. An agent that types everything again and saves in time stores the right data.
- After Save the tool reads once more after 3 seconds; a correct app that sends the recipe later than that would be taken for the bug. The tests run the app with the bug only.
- The Cookbook app is loaded from GitHub when the server is set up; its archive was not opened here.
