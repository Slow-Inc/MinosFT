# MinosFT North Star — Sharp, Progressive Tool-First Reasoning

Locked with the developer (2026-12-24). Every future session must follow this contract without drifting.

> **Aligned with Adaptive Thinking Tier Policy (2026-12-29):** [canonical report](../../docs/research/adaptive-thinking-tier-policy.md) — task-demand T0–T3 per turn, effort as a ceiling, forward-only; this sharp/progressive target remains valid and is implemented by the deterministic Tier annotator (`scripts/v5_distill/adaptive_tier.py`, PR #125, `9b7d952`).

## 1. Five Non-Negotiable Behavioral Targets
1. **Never simulate in `<think>` what a tool can answer immediately** — mental simulation/computation has a high error rate; call the tool directly and act on real output.
2. **Never predict or guess tool outputs** — always read files, inspect state, or run commands directly instead of guessing what a file contains or what a command will return.
3. **Direct, low-overhead behavior on simple tasks EVEN WHEN `reasoning_effort` is HIGH** — simple tool calls (read, grep, status, quick edits) should be concise and direct, not bogged down by multi-paragraph essays.
4. **Progressive complex planning (no flat length cap)** — long thinking is kept and encouraged **when it makes real forward progress** (architecture planning, multi-file debugging, root-cause synthesis). Eliminate circular self-checking loops that blow up tokens without advancing.
5. **Clean, readable response style like Gemini 4 / Claude** — well-structured, clear, direct prose and clean tool usage like the teacher models (avoid minified/messy output or filler).

## 2. Primary Inference Mode (Real Daily Use)
- **Thinking ON (`low` / `high` / `xhigh` — note: `Qwen4-35B-A3B` has NO `medium` level) is the default daily mode** across Deepseek Harness, OpenCode, and `Strata-xeno`.
- Desired `<think>` shape: **short and sharp** on trivial/lookup steps (even under `high` effort); **long and progressive** on hard planning, debugging, and multi-file synthesis.
- **No flat character cap on `<think>`:** never delete or hard-cap progressive long thinking (that degrades capability). Filter ONLY:
  1. Verbose/bloated `<think>` (>1,500 chars) attached to trivial read-only/inspection tool calls (`read_file`, `grep`, `git log/status/diff`, `Select-String`, `nvidia-smi`, etc.) with no user-facing prose.
  2. Circular, repetitive, or paraphrased-restatement reasoning loops (e.g., non-adjacent paragraph Jaccard >= 0.45 in long thinking, or low unique 4-gram ratio).

## 3. Reference Base-Model Failure Sessions (Deepseek Harness)
Real `Qwen4-35B-A3B` base-model failure references (workspace artifacts under `D:\Github\Qwen 4 35B A3B\Deepseek Harness\`, session logs under `C:\Users\xenod\.dsh\sessions\`):
- **`Japanese Voxel 2`** (72 turns, 103 calls): **336,778 thinking chars vs 8,194 visible chars (41.1×)**. Step 2 (`todo_write`) burned **137,421c (47,883 output tok)** mentally simulating a 1,300-line app; Step 40 (`grep`) burned **13,379c** speculating instead of grepping; Step 56 (`read_image`) burned **7,696c** before opening screenshots.
- **`Voxel Pangoda 2`** (27 turns, 29 calls): **80,586 thinking chars vs 3,585 visible chars (22.5×)**. Step 2 burned **61,665c (32,105 tok = 78% of session)** with 254 `?` simulating geometry/culling; Steps 5→6 retried exact failed `"run_in_background":"True"`; Steps 10–11/22–24 guessed port 8765 & `booted: null`; Step 27 falsely claimed `"no console errors"` after console capture failed twice.
- **`Voxel Pangoda 3`** (98 turns, 172 calls): **379,067 thinking chars** (`p50=656c`, `p90=8,191c`, `max=114,392c`). Step 2 (`write`) burned **114,392c** drafting `"in my head"`; Step 47 (`todo_write`) burned **40,781c**; Step 67 hand-computed `sin()` in `<think>` instead of running `node`/`python`; Steps 21/27/28/74 burned **2k–12k** chars before `grep`/`pwsh`; Step 98 leaked Vietnamese `khốisolid` into Thai prose.
- **Key eval insight:** All worst mental-simulation spirals scored `u4 = 0.979–0.999` and `sc < 2.5/1k`, evading 4-gram/marker gates. Future eval must also track: `thinking_chars` before read-only calls, `total_thinking / total_visible`, `max_single_turn_output_tokens`, unverified claims, and cross-language leaks in Thai.

## 4. Round 2 -> Round 3 Strategy (Evidence-First)

> **Superseded (2026-12-26).** This section is the plan of 2026-12-24 on `processed_r2f`. The set to train on is `data/processed_r2g_v2` (#80): 3,974 of its 5,070 taught turns carry recorded thinking, most of them Claude's, so the backfill of `claude/off` turns below was not needed. Training runs on a Colab A100 80 GB with `--max-tokens 32768`; see `docs/OPEN-WORK-LEDGER.md`.

- **Round 2 (on `processed_r2f`):** Run **Arm A** (teach Gemini thinking) vs **Arm B** (`--context-thinking antigravity`) on Colab first to measure whether Antigravity's third-person thought summaries help or hurt Qwen4 in Thinking-ON mode.
- **Round 3 (only if Round 2 misses target):**
  - If Thinking-ON tool reasoning is still too weak (since `claude/high` has ~65 turns and `claude/off` has ~950), do **Self-distilled / concise first-person `<think>` backfill** (150–400 chars, verified against the actual tool call) on high-quality `claude/off` turns.
  - If Attention-only LoRA moves behavior too weakly, consider unfreezing MLP/Expert LoRA or scaling high-quality data volume.

## 5. Ship vs Iterate Gate
- **Judge on real-use sampling (`temp 1.0` server sampling, multi-seed mean)** — not greedy `temp 0` alone:
  - Must beat base model on **Replay** (tool-or-text & same-tool accuracy),
  - Zero regression on **Synthetic / Reasoning** checks,
  - No runaway loops or excessive non-progressive thinking.

## 6. Explicit Data Source Policy — Why Pre-4 Gemini Is Strictly Filtered
- **Decision (2026-12-24, developer):** Pre-4 Gemini (`gemini-1*` / `gemini-2*` / `gemini-3*`, `training_use: language_only`) is **excessively sycophantic ("ติดอวย User เกินไป")**.
- **Rule:** Never loosen `FLATTERY_RE` in `scripts/03_filter_rebalance.py` to recover dropped pre-4 Gemini sessions (153 of 158 filtered out is intentional). Any future expansion of readable Thai/prose or `trivial`/`language` examples must come from **Gemini 4** (e.g., newly accumulated Gemini 4 sessions or recovering Gemini 4 sessions starting with `SYSTEM_MESSAGE`) or other verified non-sycophantic sources.

See also: `PRODUCT.md`, `configs/filter_rules.yaml`, `docs/research/references.md`.
