# Other published tools under the same conditions

Three tools are run on the same bugs as our own agent, with the same language model:

| Tool | Paper | Its code |
|---|---|---|
| ReBL | ISSTA 2024, 10.1145/3650212.3680341 | github.com/datareviewtest/ReBL at 8c9ce57 |
| GUI-explorer | ACL 2025, 10.18653/v1/2025.acl-long.282 | github.com/JiuTian-VL/GUI-explorer at 01338e8 |
| ReasoningBank | ICLR 2026 | github.com/google-research/reasoning-bank at ed80611 |

`scripts/other_tools/setup.sh` fetches the code from its authors. Nothing of it is kept here.

## What every tool gets

- the bug's server, reset, with the data the report needs; the same phone; the same buggy app, newly installed
- the bug report with the test notes, word for word as our agents get it
- the sign-in text of `config/<bug>/journeys.toml`: the address, the account, and what is on the server already
- the same language model; a tool's limit on the length of an answer is left out, because this model's thinking counts towards it
- at most 100 actions (`[limits] max_steps`)
- the same bug rule (`dataset/<bug>/signature.json`), applied to the stored data or the crash log after every action.
  What a tool says about its own success is recorded and decides nothing.

## Who signs in

ReBL and GUI-explorer expect an app that is ready to use. Our agent signs the app in with the config's sign-in text and nothing
else: it is not shown the report. That part is recorded apart (`sign_in`) and counted for no tool. Then our phone helper is
stopped and the tool works alone: its own prompts, its own reading of the screen, its own actions.

Our own agent and ReasoningBank sign in themselves, and those steps are counted. So compare ReBL and GUI-explorer with our runs
**from the end of the sign-in on**.

## Each tool

- **ReBL** has no limit on its steps; ours applies. Two faults that stop its published code are worked around in
  `rebl_adapter.py` (the arguments of its crash check, the path of its prompt file).
- **GUI-explorer** first explores the app with its default settings, at most 100 actions in all (going back to an earlier screen counts too), and mines its knowledge. Then the
  server and the app are reset and it gets the report. The cost of the exploration is recorded apart (`exploration`), like that
  of our website run. Its picture search runs on the processor, which makes it slower than on a graphics card: compare its
  seconds with care.
- **ReasoningBank** is a memory method for an agent, not a tool for apps. Our agent runs as in "app alone", and the memory items
  are made with its prompts from the same recorded website run that "app with memory" was given
  (`scripts/other_tools/website-runs.json`). Call it *ReasoningBank, adapted to our setting*. The cost of making the items is
  recorded apart (`memory`).

## Run

Actions, workflow *bugs*, mode `rebl`, `gui-explorer` or `reasoningbank`. The outcome is in `tool-result.json` of the artifact.
