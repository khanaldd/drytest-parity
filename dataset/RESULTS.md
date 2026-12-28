# Long-journey bugs: results of the batch

Batch started 2026-12-10 01:56; this file is rewritten after every bug (scripts/run_long_journeys.py).

- Bugs in the batch: 1; tested to the end: 1; stopped by a problem: 0
- Bug found by the APK alone: 1 of 1 scored pairs
- Bug found by the APK with the website's memory: 1 of 1 scored pairs
- Completed comparisons outside the scored pairs: 0
- A wrong value stored, whether or not the run finished: APK alone 0, APK with website memory 0 of 1

Bug found = the run matched the known bug signature. Older unscored runs are unconfirmed. Each cell:
how the test ended, its steps, and its verdict. Every bug's folder has the full table (checkpoints, tokens,
saved data) in its README.md.

| # | Bug | Website | APK alone | APK with website memory | Bug found: alone / with memory | Folder |
|---|---|---|---|---|---|---|
| 1 | nccookbook-118 | finished, 13 steps, reference | finished, 31 steps, STATE_MISMATCH, stored: missing entries | finished, 25 steps, STATE_MISMATCH, stored: missing entries | yes / yes | [nccookbook-118/](nccookbook-118/README.md) |

## Paired report runs

| Bug | Run | Steps | Input + output tokens | Seconds | First signature (step / seconds) |
|---|---|---:|---:|---:|---|
| nccookbook-118 | APK alone | 31 | 75399 | 368.0 | 22 / 270.71 |
| nccookbook-118 | Website | 13 | 31782 | 81.0 | - |
| nccookbook-118 | APK with website memory | 25 | 69340 | 299.0 | 16 / 189.77 |
