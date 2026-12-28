# The dataset

[ALL-BUGS.md](ALL-BUGS.md) lists every bug; `all-bugs.json` is the same list for programs. A bug is a public report of a real user: the Android app stores wrong data on the server, or none, while the app's own website does the same task right.

| In a bug's folder | |
|---|---|
| `bug-report.txt` | the report, word for word; the agents get only its title and text |
| `bug.md`, `app.txt`, `journey.txt`, `validation.md` | the record: versions, cause, steps, what was checked |
| `apk-before.txt`, `apk-after.txt` | the app version with the bug and the one with the fix: address, size, checksum |
| `signature.json` | the rule that tells from the server's data that the bug showed; no agent sees it |
| `proof/` | the separate proof, with screenshots and the stored data |

`config/<bug>/` says how the tool runs it, and `docker/<bug>/` starts its server. `gitnex-long` is a long task without a bug.

No test results are in this repository yet: all bugs are run from the start with one version of the tool.
