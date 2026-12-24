---
name: dataset-quality-over-volume-2026-12-24
description: Developer decisions after the data-loss funnel of 2026-12-24 — translate Claude's Thai thinking via Gemini Enterprise, keep clink-delegated runs as subagent data (reversed same day), keep the 3% session cap for coverage, never raise max_off_share for volume.
type: project
---

# Dataset: quality and coverage over volume (decided 2026-12-24)

Context: a funnel from `full_normalized_v2` to the built pool showed that the scarcest
data, tool turns *with* thinking, is lost first. The biggest single loss:
`03_filter_rebalance.py` `_clean()` blanks Claude `reasoning_content` that contains Thai
(`norm.should_drop_thai_prose`) — **1,973 of 2,730 Claude thinking turns (72%)**, and they
really are Thai (1,434 at ≥70% Thai letters). `max_off_share` (0.5) was binding on the v2 pool,
so every lost thinking token also removed one `off` token from `tool`/`recovery`. After the
translation landed, `processed_r2g` sits at `off_share: 0.30` — no longer binding.

## Decisions
1. **Translate Claude's Thai thinking to English through Gemini Enterprise**, then feed the
   rewritten examples through `--examples` (#19). Keeps the teacher's real reasoning;
   the Thai-prose rule (ADR 0001) stays as it is.
2. **Clink-delegated runs are kept as subagent data** (reversed later the same day, #25 / PR #26).
   First decided "skip", then the developer pointed out a clink brief is the same kind of data as
   a native Claude Code subagent run, which was already kept, and that it teaches working as a
   subagent. `SKIP_PROMPT_RE` now drops only the PAL planning role (its answers are PAL's JSON
   schema) and the `bench_edit.py` / `STDIN_OK` probes. Measured: 286/311 formerly skipped Codex
   records yield 374 examples, 4.07M tokens, all `off` — role coverage, not volume, while the off
   budget bound (v2 pool).
3. **Keep `max_session_share` at 3%.** Coverage of many cases beats letting one long session
   (733K high tokens in Antigravity) set the style; the 440K high tokens it costs are accepted.
4. **Quality first: do not raise `max_off_share` to get volume.** More no-thinking examples
   teach not thinking, against [[sharp-progressive-reasoning]] (Thinking ON is the daily mode).

5. **The one-line goal (developer, same day): Claude's sharp thinking, Gemini's readable language.**
   Decisions and the *content* of thinking come from Claude; the *wording* of thinking and of
   answers comes from Gemini. So the thinking sources rank: Claude's own English thinking →
   Claude's Thai thinking translated by Gemini (translate only, never expand) → Gemini backfill
   written in Claude's terse, grounded style → Antigravity thinking (its weight decided by the
   Round 2 Arm A/B result, not by guess). Measured on the v2 pool: ~75% of the high-effort tokens
   assemble() keeps are Antigravity (Gemini) thinking, only ~0.64M are Claude's.
6. **Multi-step is the point, and it is under-served:** of 584 picked examples (v2 build), 35%
   teach one step and only 34 (6%) edit then verify. Selection should favour complete
   call → fix → verify loops and cap single-step examples.

## How to apply
- The lever for a fuller dataset is **more good thinking tokens** (translation, backfill),
  not looser gates.
- A build manifest must say which inputs it read — `processed_r2f` did not (nor did `processed_r2g`, built before #23 merged), and
  `full_normalized_v2` was written after it.
