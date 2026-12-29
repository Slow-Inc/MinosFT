---
name: qwen4-efficiency-dataset-policy
type: project
description: 2026-12-28 dataset policy for Qwen4-35B's token spraying and circular thinking: rewrite-only teaching for summarised teachers, a routine-action thinking budget, and no empty thinking blocks in context.
---

# Qwen4 efficiency dataset policy (2026-12-28)

Locked from the real Deepseek Harness audit of base `Qwen4-35B-A3B` (10 sessions / 9 projects under `D:\Github\Qwen 4 35B A3B\Deepseek Harness`, 661 steps) against all local Claude logs, and the primary-source evidence check.

> **Policy update (2026-12-29):** current adaptive-thinking/benchmark/eval policy is [Adaptive Thinking Tier Policy](../../docs/research/adaptive-thinking-tier-policy.md): T0–T3 task-demand per turn, effort as ceiling, benchmark logs as training data for weak areas (not held-out eval), separate SWE/Taste primary quotas, deterministic Tier annotator (`scripts/v5_distill/adaptive_tier.py`, PR #125). The v5 efficiency caps below remain background for v5 and are not a fixed-model Tier mapping.

**Evidence:**
- Report: `docs/reports/2026-12-28-qwen4-behavior-dataset-adjustment.md`
- Issue: [#111](https://github.com/Slow-Inc/MinosFT/issues/111)
- Qwen4 log audit: `data/analysis/qwen4_logs/` (summary, step metrics, curated examples)
- Claude baseline: `data/analysis/claude_logs/`
- Research: `docs/research/2026-12-28-qwen4-efficient-behavior-evidence.md`

## What base Qwen4 did in the real DSH sessions

- 661 steps, 974 tool calls, **1,129,455 output tokens** and **2,144,398 thinking chars** for only 71,884 visible chars (think:visible **29.83×**).
- 275 steps thought ≥1k chars, 144 ≥3k, 41 ≥10k, 10 ≥30k; those ≥10k steps hold **57% of all thinking chars**. 19 steps emitted ≥10k output tokens; those 19 hold **37% of all output tokens**.
- 103 read-only steps spent 182,358 thinking chars; 60 mental-simulation steps spent **1,287,942 thinking chars (60.1% of all thinking)** — the largest failure mode, not only loops.
- 30 repeated identical tool calls, 12 repeated failed core calls, 16 calls with string booleans, 20 invalid-args errors, 56 guess-without-evidence steps, 14 final claims (11 supported, 2 partial, 1 unsupported).
- Strengths to keep: 119 write→verify-within-2-steps, 93 verify-after-write success, 19 failed→fixed loops, 206 self-correction steps, 168 browse calls, 62 read_image calls.

## Dataset rules (implemented in `configs/filter_rules_v5.yaml` and `scripts/03_filter_rebalance.py`)

1. **Rewrite-only teaching for summarised teachers.** For `claude-opus-5-6` and `claude-fable-5-2`, a turn is `train=True` only when it carries `v5_source` from `06 apply` (Stage 2 on-policy rewrite). Original `I'm …ing` narrator summaries stay context only. A window left with no rewritten thinking is dropped, never taught as `off`.
2. **Routine-action thinking budget.** A read-only call preceded by >`readonly_think_chars` (v5 build: **1200**) characters of thinking is context-only, for every teacher including protected ones. Complex edits/writes and error recovery keep progressive depth.
3. **No empty `<think></think>` in thinking-mode context.** Qwen4's template renders missing `reasoning_content` as an empty block; vLLM #72149 shows empty prior blocks raise the next-step skip probability in 6 of 8 comparisons. 79% of the baseline v5 thinking-mode examples had at least one empty block. The v5 build uses `empty_thinking_context: fill` for **non-taught** context turns only: a minimal action-grounded line (`Next I will call the <tool> tool.`), masked from loss; `check_dataset --forbid-empty-thinking` asserts none remain. `drop` mode also exists but would have left ~109 of 554 rewritten-bearing thinking examples. `off` examples stay intentionally thought-free.
4. **Concise thinking is taught at `high`.** `effort_gears.low_below: 0` in the v5 config: Deepseek Harness runs Qwen4 at effort high, so short routine thoughts must not be re-labelled `low`; only a genuinely long thought (>4000 chars, Opus 5.6/Fable 5.2) goes to `xhigh`.
5. **Rewrite prompts, gate and Judge demand decide-and-act.** Stage 1/2 prompts require the minimum reasoning that justifies the next action and stop; per-action hints (inspect 1–2 sentences / ~60–250 chars, command ≤2 sentences); `key_points` ≤6. `run_tier1_gates(action_kind=...)` rejects inspect >700 chars / command >1,000 chars; no cap for edit/write or error recovery. Judge explicitly rewards shorter traces at equal coverage and penalises reciting history/checklist or over-explaining routine actions. `action_kind` is threaded through every `build_stage1_messages`/`build_stage2_messages`/`run_tier1_gates` call site in `scripts/v5_distill/pipeline.py`.

## Build / verify

```bash
python scripts/06_guided_thinking_rewrite.py apply \
  --input data/interim/full_normalized_v7_translated.jsonl \
  --accepted data/interim/guided_thinking_v5/all_train/accepted.jsonl \
  --accepted data/interim/guided_thinking_v5/v5_1_opus55/accepted.jsonl \
  --output data/interim/full_normalized_v8_guided.jsonl

python scripts/03_filter_rebalance.py \
  data/interim/full_normalized_v8_guided.jsonl \
  data/interim/remote_desktop-c9hjhe0_enabled_sources_v7.jsonl \
  data/interim/reasoning_opus56/anchors_opus56_normalized.jsonl \
  data/interim/collector_2026-12-24/verified/language_neon.jsonl \
  data/interim/collector_2026-12-24/verified/language_carbon.jsonl \
  data/interim/collector_2026-12-24/verified/trivial_neon.jsonl \
  data/interim/collector_2026-12-24/verified/trivial_carbon.jsonl \
  data/interim/collector_en_language_v2/language_en_neon_v2.jsonl \
  data/interim/gemini_enterprise/all.jsonl \
  data/interim/gemini_enterprise/planning_progressive.jsonl \
  data/interim/helium_language.jsonl \
  data/interim/helium_trivial.jsonl \
  --examples data/interim/gemini_enterprise/prose_with_think.jsonl \
  --tokenizer data/interim/qwen4_tokenizer_compat \
  --config configs/filter_rules_v5.yaml \
  --out data/processed_r2g_v5 --workers 12

python -m train.check_dataset data/interim/qwen4_tokenizer_compat 32768 \
  data/processed_r2g_v5/train.jsonl data/processed_r2g_v5/val.jsonl \
  --images data/interim/images_v7 --forbid-empty-thinking
```

At build time 3,313 rewrites were accepted; 1,369 queued turns were still unaccepted and stay context-only. **Built dataset `data/processed_r2g_v5` (2026-12-28):** 1,759 examples (1,622 train / 137 val), 13,162,961 tokens; taught thinking 2,079 turns = 1,791 rewritten (86.1%) + 288 original (13.9%, from non-summarised teachers); 0 empty `<think></think>` context turns (2,185 non-taught context turns filled); 0 mixed-voice examples; p50/p90/p99/max thinking = 902 / 1,874 / 3,675 / 9,309; `check_dataset --forbid-empty-thinking` passes after pruning 6 examples over 32,768. 186 examples without taught rewrites were dropped and 51 overlong-readonly turns untaught. The baseline build under the old rules is `data/processed_r2g_v5_baseline` (kept for comparison only, **do not train on it**: 44.5% of taught thinking is original and 79% of thinking-mode examples still have an empty `<think></think>`).

**Build caveat:** full `03 --config configs/filter_rules_v5.yaml` rebuilds were killed twice by host process-pool failures (`BrokenProcessPool`, no Python traceback; `LiveKernelEvent`/`nvlddmkm` events near the same time) and the 4-worker attempt was still running after 18 minutes. The dataset above is a deterministic post-process of the completed baseline using the same predicates; a 6-session smoke build and the first 200 sessions with 4 workers passed, and `03` now fills context thinking before the token-budget trim for the next rebuild. Rebuild after the next Stage 2 round; update this note with the new numbers.

## Caveats

- Do not over-compress: dymoo's Qwen4 concise-LoRA report shows that supervising too-concise synthetic thinking caused premature `</think>` clipping (HumanEval −6.7 pp, BFCL −6.0, HaluEval −9.2). Keep on-policy Stage 2 rewrites, lossless `premise_coverage` hard gate, and no caps on complex edits/recovery. Add a `</think>`-clipping rate to eval.
- The 2026-12-24 report covered only 3 sessions. This audit covers the 10 sessions whose projects still exist under Deepseek Harness (`Google 1`, `Japanese Voxel 1`, `Voxel Pangoda 1` were moved out and are excluded). Don't mix the two scopes in future reports.
- `apply` reports 1 duplicate match (`e63ca09beac951cf::m1::dbf2e397a430`, two Fable 5.2 sessions with the same first message and same original thinking digest); both received the same rewrite. One turn; noted, not fixed.
