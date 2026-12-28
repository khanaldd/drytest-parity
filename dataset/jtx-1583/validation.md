# Validation: jtx-1583

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51609151829
- The app with the bug stored the copy without its parent in 3 of 3 runs and on a second way; the fixed app (3 of 3) and the website stored it with the parent.

## Checked here on 2026-12-24
- By hand on the emulator, fresh install: Parity umbrella, its subtask Parity child 1583, Create copy, Copy as Todo, Save. Eight seconds later the server held the copy without RELATED-TO, and the original with it.
- A new task goes to the phone's own collection Local, which never reaches the server, until another one is chosen. Both app runs are told to use parity1583.
- DAVx5 4.5.9, used for the other calendar and task apps, refuses this version ("jtx Board too old, minimum required version: 2.10.00"). The proof's DAVx5 4.4.3.2 is used here.
- The rule was tried on four made-up states of the list: the bug, the right copy, a copy with another title, and a link without a copy. Only the first one counts.
- The proof's 30 actions also fill dates, a priority and a category. The report asks for the date and the description of the copy; the way above takes about 14 steps.
- Not tried here: the fixed version, and the way on the website, which the proof has and the website run shows.
