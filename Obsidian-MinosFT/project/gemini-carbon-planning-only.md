---
name: gemini-carbon-planning-only
description: Gemini 4 Carbon is language data without thinking (since 2026-12-26 its thinking is not taught at all, not even for planning); collected only via Gemini Enterprise, never generated in Antigravity.
type: project
---

# Gemini Carbon — thinking for planning only, Enterprise-only

Decided by the developer, 2026-12-24.

> **Superseded in part on 2026-12-26 (#86, [[project/thinking-from-claude-only]]).** The developer
> wants no reasoning but Claude's, so Carbon's thinking is no longer taught, planning included.
> What still holds below: Carbon prose without thinking is language data, and Carbon is collected
> through Gemini Enterprise only. In `data/processed_r2g_v4` (2026-12-26) Carbon gives 118
> `language` and 109 `trivial` examples and no assistant turn with thinking; `planning_carbon.jsonl`
> is not among the inputs in its manifest. The two bullets under "How to apply" on planning rows
> and on `processed_r2g` describe the sets of 2026-12-24, not the current one.

## The rule
- **Carbon's thinking is training data only for multi-step planning** (long progressive
  `<think>` before a plan). Carbon thinks at length even on a bare greeting ("สวัสดี"), so
  its thinking must never be attached to a simple prompt — against target #3 of
  [[sharp-progressive-reasoning]].
- **Why keep it at all:** its thinking is efficient and progressive, with no circular
  self-checking loops — exactly the long-planning shape the north star wants.
- **Carbon's visible prose is fine for teaching Thai** (`language` slice) as long as the
  thinking is not carried: language skill does not depend on the thinking. Corrected by the
  developer the same day, after an agent wrongly excluded all Carbon prose.
- **Collect Carbon only through Gemini Enterprise.** Carbon in Antigravity burns far too
  many tokens to be worth running, so **no new Carbon data is generated in Antigravity**.
  Antigravity can only contribute logs that already exist — and there are none: the
  developer has never run Carbon in Antigravity (local normalized pool: Carbon 0 turns).

## How to apply
- `collector_2026-12-24/verified/language_carbon.jsonl` (118) is in scope: every row already
  has `reasoning_content: ""`, and `build_examples()` puts all 118 in `language` / effort `off`
  (checked 2026-12-24). Any new Carbon language row must likewise arrive with thinking empty.
- `trivial_carbon.jsonl` (76) has empty thinking too and builds as `trivial` / `off`; whether
  it is in scope was not stated by the developer — ask before relying on it.
- Carbon planning rows (`gemini_enterprise/planning_carbon.jsonl`) keep their thinking. Since
  #27, `03_filter_rebalance.py` `_slice` routes a tool-free `gemini_enterprise` row to `planning`
  when its longest thinking exceeds `examples.planning_min_chars`; shorter-thinking rows still
  go to `reasoning`.
- `trivial_carbon` rows **are** in `processed_r2g` (`trivial`: 39 EN + 37 TH from
  `gemini-4-carbon`, 2026-12-24) even though their scope was never confirmed — the ledger
  carries this as a developer decision.
- When briefing Gemini collectors: Carbon = planning (with thinking) or Thai prose (thinking
  discarded); never Carbon thinking on trivial/short prompts.
