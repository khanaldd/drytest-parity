# Validation: element-1757

## Proof from the crawl repository
- Case: element-1757
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51356312125
- Date (UTC): 2026-12-23T14:58:20.447334+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"formatted_body_suffix": "blubb blibli <3 testo"}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli <3 testo"} |
| buggy-2 | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli <3 testo"} |
| buggy-3 | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli <3 testo"} |
| fixed-1 | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli &lt;3 testo"} |
| fixed-2 | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli &lt;3 testo"} |
| fixed-3 | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli &lt;3 testo"} |
| second-route | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli <3 testo"} |
| website | {"formatted_body_suffix": null} | {"formatted_body_suffix": "blubb blibli &lt;3 testo"} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
- By hand on the emulator (Android 17) with the test's own tool, 14 steps with connecting: the reply "blubb blibli <3 testo" was stored with a raw "<" after </mx-reply>. The rule matches it, and does not match the same text with "&lt;".
- In reply mode the send button is named "Reply", like the menu entry before it.
