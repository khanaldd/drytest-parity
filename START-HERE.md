# Start here

Parity tests whether an AI agent finds a real bug in an Android app from the user's bug report alone, and whether
memory from a website run of the same report helps it get there in fewer steps and less time.

1. **APK alone**: the buggy app and the bug report. No website memory.
2. **Website**: the same report on the app's website, on a reset server. It stores the right data.
3. **APK with website memory**: the same as 1, plus the memory of the website run.

The runs are compared by what the server stored. The agents are never told the fix or the right value by us.

## Check without starting anything

```powershell
.\.venv\Scripts\python.exe scripts/run_long_journeys.py --check
```

## Run one bug

```powershell
.\.venv\Scripts\python.exe scripts/run_long_journeys.py nccookbook-118 --blank
```

Run one test at a time: they share the emulator. The results go to `results/long-journeys/<bug>/`.

## Where things are

- `dataset/`: the bug reports, the app versions, and how each bug shows in the stored data
- `dataset/CRAWL-PROMPT.md`: the prompt for finding more bugs that are proven to reproduce
- `config/<bug>/` and `docker/<bug>/`: how to test each app, and its server
- `src/parity/`: the tool

The GUI journeys were removed on 2026-12-22. Their last state is commit `46e5d05`.
