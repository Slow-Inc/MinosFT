---
name: thinking-from-claude-only
description: Thinking is taught from Claude models only (2026-12-26, #86); Gemini 4 is language data — prose without tools and without thinking; the Gemini-written translations of Opus 5.5 / Sonnet thinking stay; training moves from Colab to RunPod
type: project
---

# Thinking from Claude only — Gemini 4 is language data

Decided by the developer, 2026-12-26. Implemented in #86; the set built with it is `data/processed_r2g_v3`. The set to train on is `data/processed_r2g_v3_1`: the same set without the progress lines of thinking summaries (#93).

## The rule
- **No reasoning from any teacher but Claude.** `examples.thinking_models` in `configs/filter_rules.yaml` is `claude-*`.
- **Gemini 4 may teach language.** A prose answer of Gemini without tools is taught, with its thinking removed (reasoning effort `off`). A tool-use example of Gemini is left out of the set.
- This replaces the part of [[gemini-carbon-planning-only]] that used Carbon's thinking for multi-step planning: no Carbon thinking is taught now.

## The translations stay
The Thai thinking of Opus 5.5 / Sonnet is taught through an English translation that Gemini Neon wrote
([[dataset-quality-over-volume-2026-12-24]]). Asked on 2026-12-26 whether to keep these turns or drop them, with keeping
them as the recommendation, the developer answered "do as said". **Read as: keep** (the agent's reading of that answer):
the wording is Gemini's, the reasoning is Claude's.

## Where training runs
The developer moved training from Colab to RunPod on 2026-12-26. **Nothing is rented, not even for a probe, before the
set to train on is final and checked**: fine-tuning costs money, and a run on a set known to miss the goal is wasted.

## How to apply
- A new source of another model: it is language data unless the developer adds it to `thinking_models`.
- Do not bring Gemini thinking back as "planning data" on the strength of older notes.
