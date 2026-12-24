# Agent Workflow

How agents plan and implement in `Slow-Inc/MinosFT`, and which skills to invoke automatically.

## Development workflow

When planning or implementing a feature, follow this order:

1. **`/grill-me`** — stress-test the concept first (interview-style)
2. **`/grill-with-docs`** — challenge the plan against existing ADRs in `docs/adr/`
3. **Survey the change sites** — enumerate every place the change touches, before the plan exists
4. **`/to-prd`** — create a PRD from the grilled plan (one PRD per epic), carrying the survey as its change inventory
5. **`/to-issues`** — break the PRD into GitHub issues on `Slow-Inc/MinosFT` with triage labels (one issue per deliverable)
6. **`/tdd`** — implement test-first, then make the tests pass

Hard ordering: **PRD → issues → PR**. Never open a PR without a referenced issue.

## Auto-triggered skills

| Trigger | Skill | Condition |
|---|---|---|
| Bug / error / stack trace | `/debug-mantra` | Start a debug session every time |
| After fixing a bug | `/post-mortem` | Record root cause + fix + validation |
| After writing or changing code | `/simplify` | Before committing — check over-engineering |
| Before merge / ship | `/code-review` + `/scrutinize` | Correctness + outsider perspective |
| Touching a security boundary / secret redaction | `/security-review` | Every time code touches redaction, credentials, tokens, or `data/` boundaries |
| After implementation | `/verify` | Confirm the pipeline script / behavior works on real fixture data |

## Verification mandate

The fast verification command is `python -m pytest tests/ -q` (no lint or typecheck yet). It is not yet in `.claude/t4.json` `"verify"` — that lands with the Python CI swap (`docs/OPEN-WORK-LEDGER.md` Track 2), and the two must stay in sync. Verify every data-pipeline change against synthetic or redacted fixture logs (never commit raw `data/` or `*.jsonl`), and visually inspect normalized sample outputs before starting a training run.
