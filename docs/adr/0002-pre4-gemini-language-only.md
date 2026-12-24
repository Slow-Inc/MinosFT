# ADR 0002: Pre-4 Gemini as Language-Only Data, Argon at Neon Tier

- **Status:** Accepted
- **Date:** 2026-12-22
- **Area:** Data Curation
- **Amends:** [ADR 0001](0001-teacher-selection-and-adaptive-reasoning.md) (pre-4 Gemini exclusion, Gemini 4 tier order)
- **Issue:** #8

## Context

Natural Thai prose is limited to Gemini, and the local logs hold few Gemini 4 sessions. Older Antigravity sessions contain more Gemini prose, but ADR 0001 excluded every pre-4 model. Those logs have no `model` field; most name the model in a `Model Selection` line inside the user step.

## Decision

1. Pre-4 Gemini (`gemini-1*`, `gemini-2*`, `gemini-3*`) may be used for language training only, in Thai or English. It stays on `global_model_denylist`, so it is never a tool-use or reasoning teacher.
2. An answer qualifies only when no tool was called since the user prompt and it has at least 200 characters. It becomes a separate prompt/answer record with no tool calls, empty `reasoning_content`, `thinking_tier: null`, and `training_use: "language_only"`.
3. `tools_used_earlier` marks answers from sessions that had already used tools, because they may refer to output that is not in the record.
4. When a turn has no `model` field, the latest `Model Selection` line decides. Turns with neither stay excluded.
5. `gemini-4-argon-*` gets the same tier weight as `gemini-4-neon-*` (`1.5`). Pre-4 Gemini gets `0.5`, below Hydrogen (`0.6`).

Implemented in `configs/filter_rules.yaml` (`language_policy`, `sources.antigravity`) and `normalize_antigravity_file()` in `scripts/02_redact_normalize.py`.

## Alternatives considered

- **Keep answers that follow tool calls, without the tool steps:** rejected. It would teach the model to state results it never observed.
- **Keep full pre-4 sessions with a loss mask:** rejected for now. No training script exists to honour the mask, so a missed mask would train on banned tool calls.
- **No minimum length:** rejected. 166 of the short answers were injection-test probes that answered `AGY_BLOCK_9Q4` to a request for `PONG`.

## Consequences

- The local logs yield 158 language-only records (146 Thai, 12 non-Thai). 146 of the 158 have `tools_used_earlier: true`.
- Reading the Antigravity CLI store and the `Model Selection` line raises Gemini 4 sessions from 15 to 21.
- `scripts/03_filter_rebalance.py` must not count `language_only` records toward the tool, reasoning, or trivial-prompt parts, and must not train on their empty thinking as a target.
