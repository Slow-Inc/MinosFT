# Interactive Claude Benchmark Runner (`scripts/bench_runner`)

Runs folders matching `<prefix><num> - <title>/PROMPT.txt` (e.g. `u01 - ...`, `o06 - ...`, `a01 - ...`, `f01 - ...`, `c01 - ...`) as **interactive** `pure-claude` sessions (never `-p`, which drops readable thinking summaries), with parallel console windows, rate-limit detection + auto `--resume`, and resumable `done.json` tracking.

## Usage (PowerShell 7 / `pwsh`)

```powershell
pwsh -NoProfile -File scripts/bench_runner/run-interactive.ps1 `
  -Root "<path-to-benchmark-folder>" `
  -Model claude-opus-5-6 `
  -Effort xhigh `
  -Concurrency 4
```

## Important Rule: Never Run Inside the Project Repo
- **Always** place `-Root` in a **separate standalone directory outside `MinosFT`** (e.g., `<workspace>/benchmarks/<pack>`), **never** inside the repo tree (`MinosFT/data/...`). Running inside the repo auto-loads `CLAUDE.md` into the session and can trigger false-positive safeguards. `run-interactive.ps1` enforces this by refusing any `-Root` whose parent hierarchy contains `CLAUDE.md`.

## Live Controls (inside `<Root>/_bench-logs/`)
- `concurrency.txt` — single integer (`1`–`16`), re-read every 10s to scale parallelism live.
- `order.txt` — folder IDs (one per line) to prioritize ahead of alphabetical order.
- `stop-at.txt` — `yyyy-MM-dd HH:mm` local time; stops launching new folders while letting active sessions finish cleanly.
- `<id>/done.json` — marks a folder as completed (skipped on resume).
