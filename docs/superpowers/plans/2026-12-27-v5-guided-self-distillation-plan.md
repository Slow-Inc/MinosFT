# MinosFT v5 Plan — Teacher-Guided Self-Distillation, Rubric Feedback & Preference Harvesting

- **Date:** `2026-12-27`
- **Status:** `LIVING`
- **Target:** `data/processed_r2g_v5` (next SFT dataset after `processed_r2g_v4`) + optional Stage 2 On-Policy DPO/RPO
- **PRD Spec:** [2026-12-27-v5-autonomous-guided-distillation-prd.md](../specs/2026-12-27-v5-autonomous-guided-distillation-prd.md)
- **Implementation:** `scripts/06_guided_thinking_rewrite.py`, `scripts/v5_distill/`, `tests/test_guided_thinking_rewrite.py`
- **Related records:** `DONE.md`, `docs/OPEN-WORK-LEDGER.md`, `docs/research/references.md`, `docs/reports/2026-12-27-round-2g-run-h100-nvl.md`, `Obsidian-MinosFT/project/sharp-progressive-reasoning.md`

---

## 0. Core Contract (TL;DR — Non-Negotiable Rules)

> **Read this section first.** Any agent implementing or reviewing `v5` MUST enforce all five rules below:

1. **Convert Summarized Thinking -> Direct Engineering Reasoning (Stage 1 — `opencode-go/deepseek-v4.1-flash`):** Running in high-concurrency async batch mode on PC (`GPU 0%`, AIMD throttling `4–24` slots, dedicated API key via `.env.local`), `deepseek-v4.1-flash` converts each turn's sanitized decision notes + causal context (`[turn 1..t-1]`, plus real images) + turn `t`'s action into **direct, no-fluff engineering reasoning (`stage1_reasoning`)** + atomic **`key_points[]`** + automatic Stage 1 Context-Aware Language Self-Review. *(Empirical finding 2026-12-27: Anthropic's `Opus 5.6` gateway blocked transcript-to-reasoning requests under AUP; we do not bypass safeguards.)*
2. **Iterative Self-Distillation Rewrite With `Qwen4 v4` (Stage 2 — Colab A100 80GB Batch):** **`Qwen4 v4`** (`Base Qwen4-35B-A3B` + `v4` LoRA adapter, per `STaR` `arXiv:2203.14465` / `Iterative RPO` `arXiv:2404.19733`) rewrites `<think>` in its own crisp, concise voice using `stage1_reasoning` as its strict foundation:
   - **Why `Qwen4 v4` over raw Base for Stage 2:** Higher `pass@1`, `3.2×` shorter thinking, far less mental code-drafting, while keeping 100% Base MLP/MoE weights; any rare `v4` loops are caught in `0 ms` by Tier 1 Gate and harvested directly as high-value DPO `rejected` examples.
   - **100% lossless:** EVERY thought, fact, observation, and reason from `stage1_reasoning` / `key_points[]` MUST remain intact (`missing_points == []`).
   - **Teacher foundation only:** May NOT invent a new base premise (`invented_premise == false`), **but MAY think further / extend deeper along the foundation** so long as it converges on turn `t`'s exact action.
   - **CRITICAL TRAINING RULE:** Final `v5` QLoRA MUST initialize fresh from clean **Base `Qwen4-35B-A3B`** weights (NEVER stacked on top of `v4` weights) so `v5` never inherits `v4`'s `Still writing` / narrator weights.
3. **No Fixed Upper Length Cap — Efficiency & Forward Progress Only:** Do **NOT** reject a rewrite simply because it is longer than `stage1_reasoning` or the original summary (`max_thinking_chars: null`). Only reject **looping, repetition, whole-file simulation, or inefficient/non-progressive filler**.
4. **Model-Based Scoring & Rescoring Against Stage 1 Reasoning (Stage 3 — PC Async Batch, `GPU 0%`):** After passing the fast deterministic gate (Stage 3A) + Context-Aware Non-EN/CJK Self-Review, **`deepseek-v4.1-flash` (multimodal)** compares Stage 2's rewritten `<think>` directly against `stage1_reasoning` + `key_points[]` + real images and scores it **`0–10`** on a 4-axis rubric + returns targeted `feedback`.
   - Failed attempts (`score < 7` or Hard Gate fail) are saved as DPO `rejected` and queued into a compact retry batch (`max_retries = 3`); **every retry is rescored by the Judge**.
5. **Dual Use of Final Scores:** Accepted rewrites carry their Judge score to (a) weight/prioritize SFT examples (Score-Weighted SFT + SAD `[REASON]`/`[ACT]` weighting) and (b) build on-policy `(chosen 9–10, rejected <7)` pairs for optional Stage 2 DPO/RPO.

---

## 1. Context & Empirical Diagnosis (Why v5?)

`Round 2g v4` (`data/processed_r2g_v4`: `1,915` examples, `16.4M` tokens, `1,598` pictures) was trained for 1 epoch on an H100 NVL (`419/419` steps, `val loss 1.4523 -> 1.0664`, merged with stochastic Q8_0). Real-world tests confirmed strong behavioral and design transfer:

- **What already succeeded in `v4`:**
  - Zero Base-style circular mental simulation (`30k–137k` chars before writes eliminated; `Strata-xeno` ran `101/101` steps up to `199,081` context tokens at `med 477` output tokens/step, `max 9,360`, `0` CJK, `reasoning_repeat_coverage = 0.000`).
  - Cross-harness agentic generalization (spawned parallel `subagent` in Step 2 on Deepseek Harness despite only `23` taught `Agent` calls in `v4`, vs `0/778` calls by Base `Qwen4-35B-A3B`).
  - Clear Design Taste jump on unseen holdout/val task `STRATA` (`0` matches in `train.jsonl`): editorial typography triad (`Archivo + Newsreader + IBM Plex Mono`), restrained stone/concrete palette, architectural SVG plans and 12 procedural material swatches.
- **What still needs fixing (measured directly on `data/processed_r2g_v4`):**
  1. **Summarized Thinking != Raw CoT:** Anthropic's API (`display: "summarized"`, Claude Code `showThinkingSummaries: true`) emits output from a secondary summarizer model rather than raw CoT. In `v4`, `Opus 5.6` (`53.6%`) and `Fable 5.2` (`51.1%`) open with `"I'm <verb>ing"`, contain `0/2,989` code blocks, and form runs of similarly prefixed narrator paragraphs (`266` runs of `3+`, `85` of `5+`, `16` of `10+`).
  2. **Escaped progress lines ending in a period (`.`):** `#93`'s `PROGRESS_LINE_RE` in `scripts/03_filter_rebalance.py` only stripped lines ending in `...`/`…`. Lines ending in `.` (`"Still writing the pathfinding code: ... ."`) survived across **`1,444` taught lines + `524` context (`train=false`) lines** (`131` training examples, up to **`50` consecutive `"Still writing"` paragraphs** in `train[1154]` and `94/132` paragraphs in `train[1645]`), plus near-duplicate consecutive summary paragraphs (e.g., `train[442]`).
  3. **Off-policy narrator loop trigger:** On Deepseek Harness replay requests with prior thinking in context, `v4` entered a repetitive narrator loop (`11/12` replays, `76%` narrator-voice sentences vs `3%` in the dataset), whereas `Strata-xeno` had `0` loops across `101` steps.

**Goal of v5:** Keep 100% of Claude's reasoning foundation, decision habits, tool-use discipline, and Design Taste — while moving `<think>` into **Base `Qwen4-35B-A3B`'s own on-policy reasoning distribution**, eliminating summarizer status-line repetition, and harvesting teacher-scored preference pairs for optional Stage 2 DPO/RPO.

---

## 2. Research Grounding (Verified Primary Sources)

| Primary Source | Core Empirical Finding Applied Here |
|---|---|
| **Li et al., NeurIPS 2023** — *Repetition In Repetition Out* ([arXiv:2310.10226](https://arxiv.org/abs/2310.10226)) | Repetitive degeneration in generation correlates directly with repetitive patterns in fine-tuning data and is not fixed by scale or standard SFT alone; repetitive structures must be removed from training data. |
| **Pipis et al., 2025** — *Wait, Wait, Wait... Why Do Reasoning Models Loop?* ([arXiv:2512.12895](https://arxiv.org/abs/2512.12895)) | Distilled student models loop far more than their teachers due to *errors in learning* (distribution mismatch) and cyclic risk aversion; raising temperature is only a stopgap — structural fixes must happen at training/alignment time. |
| **Zelikman et al., NeurIPS 2022** — *STaR: Bootstrapping Reasoning With Reasoning* ([arXiv:2203.14465](https://arxiv.org/abs/2203.14465)) | **Rationalization:** giving a model a privileged teacher hint lets it generate an on-policy rationale leading to the target decision, then stripping the hint before SFT. |
| **Yang et al., ACL 2024** — *Self-Distillation Bridges Distribution Gap in Language Model Fine-Tuning* ([arXiv:2402.13669](https://arxiv.org/abs/2402.13669)) | Rewriting teacher targets in the base model's own voice/distribution before LoRA SFT closes the distribution gap and prevents forgetting (GSM8K `29.4 -> 21.5` under standard SFT vs `29.1` under self-distillation). |
| **Zhao et al., 2025** — *Mind the Gap: Data Rewriting for Stable Off-Policy SFT* ([arXiv:2509.15157](https://arxiv.org/abs/2509.15157)) | Proactive student-side data rewriting + filtering shrinks policy gap prior to SFT; guided re-solving handles cases the student fails on first attempt. |
| **Liu et al., 2025** — *Structured Agent Distillation (SAD)* ([arXiv:2505.13820](https://arxiv.org/abs/2505.13820)) | Uniform token loss lets long `[REASON]` spans dilute `[ACT]` gradients; segment-aware weighting protects tool/action fidelity. |
| **Pang et al., 2024** — *Iterative Reasoning Preference Optimization* ([arXiv:2404.19733](https://arxiv.org/abs/2404.19733)) | `DPO + NLL` on winning vs. losing CoT trajectories stabilizes preference tuning on reasoning chains. |
| **Zhao et al., ICML 2026** — *Self-Distilled Reasoner (OPSD)* ([arXiv:2601.18734](https://arxiv.org/abs/2601.18734)) | Single model acting as privileged teacher (given reference trace) and student (no hint) demonstrates the effectiveness of privileged-context self-distillation. |
| **Official `Qwen4-35B-A3B` Template & Sampling Docs** (`data/interim/qwen4_tokenizer/chat_template.jinja`, Unsloth docs) | Template defaults to `preserve_thinking=true` (`preserve_thinking=false` strips `<think>` before the last user turn). Official Thinking-Mode sampling: `temperature=1.0`, `top_p=0.95`, `top_k=20`, `presence_penalty=0.0`, `repetition_penalty=1.0`, and `min_p=0.01` recommended on smaller quants to prevent loops. |

> **Honest caveat:** None of the papers above trained a 35B MoE (`3B` active) with rank-16 Attention-only QLoRA on quantized weights; these findings justify the design and must be validated empirically via `eval/harness_eval.py` and DSH replay.

---

## 3. Pipeline Architecture

```mermaid
flowchart TD
    A["Normalized Sessions v7 (Opus 5.6 + Fable 5.2, train-safe 4,028 turns)"] --> B["Batch Stage 1 (PC, GPU 0%, 4-24 AIMD slots): opencode-go/deepseek-v4.1-flash -> Direct stage1_reasoning + key_points[] + Lang Self-Review"]
    B --> C["export-stage2-batch -> Redacted stage2_batch_input.jsonl + images manifest (0 keys, 0 raw logs)"]
    C --> D["Batch Stage 2 (Colab A100 80GB, single session): Qwen4 v4 (Base + v4 LoRA) -> Crisp On-Policy <think>"]
    D --> E{"Batch Stage 3A (PC, 0 ms): Tier 1 Gate (catches any v4 loop!) + Lang Self-Review"}
    E -- "Fail" --> G["Queue for compact Stage 2 Retry Batch (max 3) + save as DPO rejected"]
    G --> D
    E -- "Pass" --> H{"Batch Stage 3B (PC, GPU 0%): Multimodal Judge (deepseek-v4.1-flash 0-10) + Images"}
    H -- "Score < 7 or Hard Gate Fail" --> G
    H -- "Pass (7-10 & Hard Gates OK)" --> J["accepted.jsonl -> apply -> full_normalized_v8_guided.jsonl -> 03_filter_rebalance.py -> processed_r2g_v5"]
    J --> K["Train v5 Fresh from Clean Base Qwen4-35B-A3B (NEVER stacked on v4) + SAD Weighting"]
    G -- "Exhausted 3 retries" --> FB["fallback_queue.jsonl (clean Stage 1 fallback)"]
    J --> M["dpo_pairs.jsonl (chosen 9-10 vs rejected v4 loops/<7) -> Optional Stage 2 DPO+NLL"]
```

### Escalation Hybrid Variant (Quota-Saving Option)
Because `Claude Summarized Thinking` + `action/code` already exists for 100% of turns:
- **Standard mode:** Run Stage 1 (Teacher) -> Stage 2 (Base Qwen4) -> Stage 3 (Teacher Judge) on all targeted turns.
- **Escalation mode (saves ~60–70% Teacher quota):** On routine/short turns without heavy summarizer noise, let Base `Qwen4-35B-A3B` attempt Stage 2 directly from `[1..t-1] + cleaned Summary + action`, then run Stage 3 Teacher Judge. Escalate to full Stage 1 Teacher expansion **only** on complex planning/multimodal turns or turns that fail Stage 3 on attempt 1.

---

## 4. Core Contracts & Quality Gates

### 4.1 Exact Scope (Measured on `v4`)
- **Included models:** `claude-opus-5-6` (`2,810` unique turns) + `claude-fable-5-2` (`624` unique turns) = **`3,434` unique thinking turns across `290` sessions** (covers 100% of both `taught` `2,680` and `context` `2,653` turns after deduplicating overlapping windows — saving 36% redundant work).
- **Excluded (keep as-is):** `claude-opus-5-5` (`293` taught) and `claude-sonnet-5-5` (`16` taught) — already translated via `05_translate_claude_thinking.py` (`0.7%` `"I'm ...ing"`, median `173` chars), plus all Gemini 4 `off` prose (`1,101` examples).
- **Turn Key:** Key every turn by `(session_id, msg_index, content_sha256[:12])` — **not** `tool_call_id` (since `77` taught turns have no `tool_calls`).

### 4.2 Strict Reasoning Policy (Locked with Developer)
1. **Strict Lossless Coverage (`missing_points == []`):** Every thought, observation, trade-off, and decision from the Teacher's `key_points[]` MUST appear in the Base rewrite. Nothing may be omitted.
2. **Strict Premise Fidelity (`invented_premise == false`):** Base `Qwen4-35B-A3B` must reason strictly on the Teacher's foundation. It may **not** invent a new base premise or alter the decision direction.
3. **Allowed Extension (No Hard Upper Length Cap):** Base may extend or deepen the reasoning **only along the Teacher's direction and style**, with no fixed upper length multiplier (`max_thinking_chars: null`), provided every paragraph makes genuine forward progress without looping and terminates cleanly at turn `t`'s exact action.
4. **Causal Prefix Only (`[turn 1 ... turn t-1]`):** Never pass turns `> t` to Stage 1, Stage 2, or Stage 3. Within turn `t`, Stage 1 sees turn `t`'s summary and action strictly to explain why that decision follows from `1..t-1` (zero hindsight claims).

### 4.3 Stage 3A — Tier 1 Deterministic Gate (`0 ms`, Fail = Immediate Retry)
1. **Non-empty & substance floor:** `len(base_think) >= max(80, int(0.50 * len(stage1_explanation)))` *(no fixed upper cap)*.
2. **Anti-copy check:** `word_jaccard(base_think, stage1_explanation) < 0.85` (prevents verbatim copy-pasting from Teacher so output genuinely lives in Base's distribution).
3. **Zero summarizer progress/narrator runs:** `0` matches of extended `PROGRESS_LINE_RE` (`Still <verb>ing ... .|...`, `Writing ... .|...`), and `0` runs of `>= 3` consecutive paragraphs sharing the same opening 2-word narrator prefix (`"Now I'm"`, `"Still writing"`, `"I'm checking"`, `"I'm working"`).
4. **Zero loops / mental simulation:** `unique_4gram_ratio >= 0.55`, `self_check_markers_per_1k <= 2.5` (with `#72` 1,000-char floor), `max_para_jaccard < 0.45`, **brainstorming / list-enumeration loop detection** (reject repeated bullet/numbered item runs with high template overlap such as `"- Add a row of X? No."` observed in `Voxel Pangoda v4`), and `0` fenced code blocks (` ``` `).
5. **Zero prompt / meta leakage:** `0` mentions of `teacher`, `summary`, `guide`, `explanation`, `key_points`, `rewrite`, `Claude`, `above reference`.
6. **Context-aware non-EN / CJK hygiene (no blind hard-reject/strip):** Deterministically detect Chinese (Han) or other non-EN scripts (or non-TH/EN on the `432` Thai-thinking turns) in both Base `<think>` and Judge `feedback`. Rather than blindly rejecting or regex-stripping, route flagged text + task/prompt context to **`deepseek-v4.1-flash` for context-aware self-review**: preserve intentional themed scripts required by the prompt (e.g., Japanese text for a Japanese landing page/ryokan), and have the model revise out unintentional language leaks cleanly. Preserves source turn language (`TH -> TH`, `EN -> EN`).

### 4.4 Stage 3B — Tier 2 Multimodal Judge (`deepseek-v4.1-flash`) & Teacher Calibration (0–10)

- **Locked Judge Model:** **`deepseek-v4.1-flash` (`1241`, multimodal)** via API — cross-family from Base `Qwen4` (avoids same-family self-confirmation bias), low cost, higher reasoning capability than Base, and **natively multimodal** so it inspects the real images from `data/interim/images_v7/` directly alongside `stage1_reasoning` + `key_points[]`.
- **Self-Review Language Guard:** If deterministic script detection flags unexpected Chinese or non-EN characters in Base's `<think>` or in `deepseek-v4.1-flash`'s own `feedback`, route back to `deepseek-v4.1-flash` with the task prompt so it evaluates whether the script is intentional (themed prompt) or a leak, and revises its own text when unintentional.
- **Main Teacher (Claude) Spot-Check Calibration:** Randomly sample `deepseek-v4.1-flash` judgments and have the main Teacher (Claude) independently re-score them (`10–15` turns in Pilot; `10–15%` random sample during Phase 2) to verify inter-rater agreement (`>= 85–90%` on pass/fail and `premise_coverage` hard gate) and detect judge drift early.

The Judge evaluates `Base Qwen4's rewritten <think>` **directly against `stage1_reasoning` + `key_points[]`** (plus turn images when present), scoring `0–10` and rescoring every retry attempt:

| Dimension | Score | Rule |
|---|---:|---|
| **`premise_coverage`** *(Hard Gate)* | `0–3` | All `key_points[]` and knowledge from `stage1_reasoning` preserved 100% (`missing_points == []`) AND `invented_premise == false`. **Must be `3/3` to pass.** |
| **`progress_no_loop`** *(Hard Gate)* | `0–3` | Every paragraph must add a genuinely new observation, trade-off, edge case, or verification check. **Deduct immediately** for restating an already-reached conclusion, simulating long code before writing, roundabout filler without new signal, status-narration loops, or whole-file drafting. **Zero penalty for length alone when every step advances.** **Must be `>= 2/3` to pass.** |
| **`action_alignment`** | `0–2` | Reasoning concludes naturally at turn `t`'s exact `tool_call`/visible output with zero contradiction and zero hindsight leakage. |
| **`style_and_depth`** | `0–2` | Natural first-person Base thinking voice aligned with Teacher's direction. **Explicitly separate valuable extension from verbosity:** award `2/2` when extensions sharpen trade-offs/edge cases concisely on Teacher's foundation; **deduct immediately** for verbose/roundabout prose that adds no new observation, trade-off, or check. |

**Judge JSON Contract:**
```json
{
  "scores": {
    "premise_coverage": 3,
    "progress_no_loop": 3,
    "action_alignment": 2,
    "style_and_depth": 2
  },
  "total": 10,
  "missing_points": [],
  "invented_premise": false,
  "hindsight_leak": false,
  "action_mismatch": false,
  "feedback": ""
}
```

**How Scores Drive Training (3 Outputs From 1 Pass):**
- **`9–10` (and Hard Gates pass):** Accept immediately -> SFT loss weight **`1.0`**.
- **`7–8` (and Hard Gates pass, after retries):** Accept -> SFT loss weight **`0.5–0.7`** (or filter strictly to `>= 8` if pass rate is high).
- **`< 7` or Hard Gate fail:** Reject -> send `feedback` + `missing_points` back to Base for retry (`max_retries = 3`), **and save the failed attempt as `rejected`** to pair with the eventual `9–10` `chosen` rewrite in `dpo_pairs.jsonl`.

---

## 5. Complete 9-Loophole Audit & Mitigations

Every loophole below was verified directly against `data/processed_r2g_v4` and `scripts/`:

| # | Verified Loophole | Mitigation Built Into This Plan |
|---|---|---|
| **1** | **`context (train=false)` turns hold `2,982` thinkings and `524` `Still writing .` lines** | Fix `PROGRESS_LINE_RE` globally for both `taught` and `context`, and rewrite/apply at the normalized-session level before `03` so prior context turns share the same clean style. |
| **2** | **`1,368 / 2,989` (`45.8%`) taught turns have images earlier in history (`575` answer a picture directly)** | Pass actual images from `data/interim/images_v7/` (up to `keep_images = 6`) to **all 3 stages**: Stage 1 (Teacher), Stage 2 (Base `Qwen4-35B-A3B` native VL), and Stage 3B (Judge `deepseek-v4.1-flash` native VL). |
| **3** | **Unbounded Base extensions can push `31k–32.7k` examples over `max_tokens: 32768`** | Never patch `v4/train.jsonl` in place. Apply rewrites to normalized sessions **before** `scripts/03_filter_rebalance.py` so `03` re-segments windows cleanly under `32,768` tokens. |
| **4** | **Long history prefixes (`p50 = 48.7k`, `p90 = 85.3k`, `max = 133.9k` chars)** | Compact old tool results using `03`'s exact rules (`keep_results=3`, `max_tool_result_chars=3000`, `max_old_argument_chars=400`) and process turns sequentially per session (`t = 1..k`) for maximal KV-cache reuse on `strata.exe`. |
| **5** | **Causal drift between turn `t` and `t+1`** | Update the running session prefix `[1..t-1]` with each accepted Stage 2 rewrite before generating turn `t`, matching exact training-time history. |
| **6** | **`432` Thai-thinking turns & `77` tool-free prose turns** | Key turns by `(session_id, msg_index, content_sha256[:12])` (not `tool_call_id`) and enforce explicit language preservation (`TH <-> TH`, `EN <-> EN`) in Tier 1 Gate. |
| **7** | **Pseudo-rewrite (verbatim copy) vs. Invented Premise** | Pair deterministic anti-copy check (`word_jaccard < 0.85`) with strict Teacher rubric hard gate (`missing_points == []` & `invented_premise == false`). |
| **8** | **Over-processing already-clean `Opus 5.5` / `Sonnet 5.5` turns (`309` turns)** | Exclude `Opus 5.5` and `Sonnet 5.5` from rewriting; focus exclusively on `Opus 5.6` + `Fable 5.2`. |
| **9** | **Validation leakage & unmeasurable regression** | Draw Pilot & prompt-tuning turns **strictly from `train` sessions**; record full rewrite manifest (`pass@1`, `pass@3`, fallback rate, per-gate fail counts, length distribution). Keep `val` loss comparable (`run_lora.py` already masks thinking on `val`). |

---

## 6. Phased Execution Plan & Go/No-Go Gates

### Phase 0 — Pre-Flight & Permanent Hygiene Fix
1. Review Claude's ongoing experiment on stripping old `<think>` from DSH replay requests (quantifies how much of the DSH loop is inference-history vs. dataset-attractor).
2. Patch `PROGRESS_LINE_RE` in `scripts/03_filter_rebalance.py` to strip single-sentence `Still <verb>ing ... .` and `Writing ... .` lines ending in a period (`.`), plus add regression tests covering `ex=1154`-style runs and ensuring real reasoning sentences are not falsely stripped.

### Phase 1 — Pilot Run (`30` Stratified `train`-Only Turns)
1. Build `scripts/06_guided_thinking_rewrite.py` (resumable JSONL store, pluggable Teacher/Judge adapter, local `strata.exe` OpenAI-compatible client for Base `Qwen4-35B-A3B` with multimodal image support, Tier 1 deterministic gate, Tier 2 rubric judge, retry loop, DPO pair exporter, and `apply` subcommand).
2. Select **`30` turns strictly from `train`** across 4 buckets:
   - `8` routine tool calls (`EN` + `TH`)
   - `8` error-recovery turns
   - `7` multimodal visual-critique turns (with real images from `data/interim/images_v7/`)
   - `7` heavy planning / worst `Still writing .` turns (including turns from `train[1154]` & `train[442]`)
3. **Go/No-Go Gate (Manual Inspection + Teacher Calibration + Metrics):**
   - Inspect all `30` side-by-side (`Original Summary` -> `Stage 1 Teacher` -> `Stage 2 Base` + `deepseek-v4.1-flash` Judge scores).
   - Run **Main Teacher (Claude) spot-check calibration** on `10–15` Pilot turns (including borderline scores) and verify `>= 85–90%` agreement with `deepseek-v4.1-flash`.
   - Verify context-aware non-EN/CJK self-review correctly preserves intentional themed foreign text (e.g., Japanese prompt) while revising out accidental leaks.
   - Target before scaling: `pass@3 >= 85%`, `0` prompt/hindsight/unintentional-language leaks, `0` copy-paste artifacts, visibly sharper & more natural Base thinking than raw summary, and token expansion manageable under `32,768`.

### Phase 2 — Async Decoupled Full-Scale Batch Generation (`4,028` Train-Safe Turns)
1. **Batch Stage 1 on PC (`GPU 0%`, IN PROGRESS):** Run `opencode-go/deepseek-v4.1-flash` (`--stage1-only --workers 24 --min-workers 4 --error-retry-passes 2 --timeout 240`) across all `4,028` `train`-safe `Opus 5.6` + `Fable 5.2` turns (`193` sessions, `1,042` Thai, `2,332` multimodal) with AIMD timeout throttling and automatic Stage 1 Language Self-Review (measured live at `180` turns: `98.9%` Tier 1 pass, `0` residual leaks, `\$0.00233`/turn -> `~\$9.40` total).
2. **Export Clean Batch (`export-stage2-batch`):** Package `stage1.jsonl` + sanitized causal history into `stage2_batch_input.jsonl` + `stage2_images_manifest.txt` (`0` raw logs, `0` API keys — compliant with `docs/agents/colab.md` Rules #7 & #8).
3. **Batch Stage 2 on Colab A100 80GB (`0%` Local GPU):** Load **Base `Qwen4-35B-A3B` + `v4` LoRA adapter** (`Qwen4 v4`) in a single A100 80GB session (`13.1 units/hr`, `~4–6 hrs` batched `~55–80 units` out of `201.00` available — **3–4× cheaper than T4** which cannot fit `29.3 GB` VRAM and falls back to `4–7 tok/s` CPU offload). Copy results back to PC every 15 min (`colab.md` Rule #14) and stop VM immediately upon completion.
4. **Batch Stage 3 on PC (`GPU 0%`, Parallel):** Run Tier 1 Gate (eliminating any `v4` loops and harvesting them as DPO `rejected`) + Context-Aware Language Self-Review + `opencode-go/deepseek-v4.1-flash` Multimodal Judge (`0–10`) -> compact retry batch for failed turns -> `accepted.jsonl` + `dpo_pairs.jsonl`.
5. Track progress in `data/interim/guided_thinking_v5/all_train/` (`stage1.jsonl`, `stage1_errors.jsonl`, `stage2_batch_input.jsonl`, `stage2_attempts.jsonl`, `accepted.jsonl`, `dpo_pairs.jsonl`, `fallback_queue.jsonl`, `summary.json`).

### Phase 3 — Rebuild & Verify `data/processed_r2g_v5`
1. Run `06_guided_thinking_rewrite.py apply` onto normalized `v7` sessions -> `full_normalized_v8_guided.jsonl`.
2. Rebuild with `scripts/03_filter_rebalance.py` -> `data/processed_r2g_v5`.
3. Run `python -m train.check_dataset` at `32,768` tokens with `--images data/interim/images_v7` + full hygiene scan (`0` progress lines, `0` CJK, `0` repo paths/secrets/private names, `0` split leaks).
4. **Add lightweight SAD `[REASON]` vs `[ACT]` segment loss weighting (`arXiv:2505.13820`)** alongside optional per-turn `score_weight` (`1.0` vs `0.5–0.7`) in `train/chat_mask.py` + `train/run_lora.py` (with unit tests): ensures that high-quality extended `<think>` turns (`4,000+` tokens) paired with short `tool_call`s (`~20` tokens) cannot drown out `[ACT]` gradients under `max_thinking_chars: null`.
5. **MUST-HAVE Eval Logging (`val_loss_thinking` separate from `val_loss`):** In `train/run_lora.py`, keep the existing `val_loss` (which masks `<think>` via `context_thinking=None` so `v4` vs `v5` remain apples-to-apples comparable on actions/visible replies), AND add a **separate `val_loss_thinking` metric** (computed over `<think>` tokens on `val.jsonl`) logged alongside `val_loss` in `report.json` / step logs so `v5`'s reasoning convergence is directly observable.

### Phase 4 — Train `v5` Fresh From Base & A/B Evaluation
1. Train 1 epoch QLoRA on RunPod **starting fresh from clean Base `Qwen4-35B-A3B`** (NEVER stacked on top of `v4` LoRA weights; `--max-tokens 32768`, same stochastic Q8_0 merge for a clean A/B against `v4`), logging **both `val_loss` (existing `<think>`-masked metric for apples-to-apples `v4` comparison) and `val_loss_thinking` (separate `<think>`-only validation loss)**.
2. Compare **Base `Qwen4-35B-A3B` vs `v4` vs `v5`** on:
   - `eval/harness_eval.py` (8 criteria)
   - Claude's `12` DSH replay loop probes (verify `11/12` loop rate drops to `0/12`)
   - Holdout builds (`01-VOID`, `07-NOCTURNE`) for Design Taste + visual check craft
3. **Conditional Stage 2 (`Iterative RPO / DPO+NLL`):** Only if any repetition or style drift remains after `v5` SFT, run a short DPO+NLL pass using the harvested `dpo_pairs.jsonl` (`chosen` 9–10 vs `rejected` <7).

---

## 7. Locked Architecture Decisions (Finalized 2026-12-28)

- **LOCKED — Stage 1 Teacher (Async PC Batch, `GPU 0%`):** **`opencode-go/deepseek-v4.1-flash`** via `OpenCodeCLIClient` (minimal config stripping 79k MCP overhead + dedicated key `MINOSFT_JUDGE_API_KEY` from `.env.local`), running `all_train` (`4,028` turns) with AIMD concurrency (`4–24` slots), explicit timeout jittered backoff, end-of-batch error-recovery passes, and automatic Stage 1 Context-Aware Language Self-Review.
- **LOCKED — Stage 2 Rewriter (Async Colab A100 80GB Batch, `0%` Local GPU):** **`Qwen4 v4`** (`Base Qwen4-35B-A3B` + `v4` LoRA adapter — Iterative Self-Distillation `STaR`) for crisp, concise rewrites and higher `pass@1`, with Tier 1 Gate catching 100% of any `v4` loops as DPO `rejected` pairs.
- **LOCKED — Stage 3B Judge (Async PC Batch, `GPU 0%`, True 3-Family Separation):** **`opencode-go/muse-ember-1.1`** (multimodal, `1M` context, `\$0.07/\$0.35` per 1M tokens — **11/11 (100%)** winner across 9 Flash multimodal models × 4 visual styles including Thai bar charts, dark UI clipping, SVG circuits, and isometric game ground-truth override; `24.0 s`/turn, est. `~$14.5` for `4,682` turns; eliminates Shared Blind Spot + Self-Judge Bias against Stage 1 DeepSeek & Stage 2 Qwen4; backups: `minimax-m3.1-flash` `11/11`, `mimo-v2.6-flash` `10/11` `~$5`). *(Note: `claude-haiku-5-5` triggered Anthropic `ContentFilterError` on reasoning-transcript judging and is excluded without bypass; GPT models excluded by taste policy. Full table: [2026-12-28-stage3b-multimodal-judge-bakeoff.md](../../reports/2026-12-28-stage3b-multimodal-judge-bakeoff.md).)*
- **LOCKED — `v5` Training Initialization:** Train fresh QLoRA from clean **Base `Qwen4-35B-A3B`** (NEVER stacked on `v4` weights).

**Remaining Minor Decision (Before Phase 3 Training):**
1. **SFT Weighting Mode:** Keep uniform `1.0` loss on strictly filtered `9–10` turns only, or add per-turn `score_weight` (`9–10 -> 1.0`, `7–8 -> 0.65`) alongside SAD `[REASON]`/`[ACT]` weighting in `train/run_lora.py`?

---

## 8. Recorded `v4` Empirical Gaps & Claude Feedback -> Dataset Targets (Logged 2026-12-27)

Observed across the apples-to-apples Deepseek Harness comparison on unseen task `STRATA` (`Base` vs `v4` vs `Opus 5.6 xHigh` teacher) and Claude's 40-trial first-request benchmark:

1. **Large-Write Mental Code-Drafting Still Persists Mid-Session (Claude Empirical Audit, 2026-12-27):**
   - *40-trial first-request benchmark (same request, 40 runs/model):* `v4` clearly cuts early overthinking and code-drafting: median thinking **`1,277c -> 401c`**, mean **`2,561c -> 1,509c`**, code-drafting share **`39% -> 17%`**, and first visual inspection moved up from **Step 32 (Base) -> Step 8 (`v4`)**.
   - *Full long session (`STRATA`, single run/model; code-line share estimated by syntax/CSS pattern):* total thinking was nearly equal (`Base 162,528c` / `69%` code-drafting vs `v4 165,646c` / `67%` code-drafting). `v4`'s single longest turn was **`25,496c` (`95%` drafting the entire CSS stylesheet in `<think>` before writing the same file)** vs Base's `47,337c` (`69%` code). In this long session `v4` barely used Claude's narrator phrasing (`1 / 1,554` sentences).
   - *Correction (2026-12-28, #110):* the code-drafting shares on the two lines above (`39% -> 17%`, `69%` / `67%`, `95%`) come from a loose pattern count that its author withdrew the same day. Under the strict count both models are at `1%` at the first request, and the long session was not recounted. The thinking lengths and the step of the first visual inspection stand. Do not use these shares as a target or as evidence.
   - *Root-Cause Link to Dataset:* The exact turns in `v4` where teachers perform **large file writes** are the exact turns polluted by long chains of `"Still writing..."` / repeated status-summary paragraphs (`915` period-ending `Still writing` lines in `103` thinkings; `85` thinkings with `5+` consecutive same-prefix runs). Because those turns only show status narration instead of *"how much architectural planning to do before emitting a large write without pre-drafting the whole file"*, `v4` never learned small/structured pre-write steps and fell back to Base's whole-file mental drafting.
   - *Critical Warning Against Naive Stripping:* Simply deleting those summary lines without replacing them with clean architectural pre-write reasoning risks pushing `v4` **further back** toward Base's whole-file code drafting (since Claude's code-free thinking is what suppressed code-drafting at turn 1).
   - *Targeted Scope Refinement for `v5`:* **Prioritize rewriting large-write turns and `5+` repeated-prefix status runs first** (highest ROI subset before deciding whether to rewrite all `3,434` turns), replacing status narration with concise, code-free pre-write design reasoning (architecture/layout decisions only — zero whole-file CSS/JS pre-drafting).
2. **Prompt Extension Parity (Nuanced Correction, Claude 2026-12-27):**
   - *Observed:* Both `Base` and `v4` added comparable numbers of unprompted elements in different styles — `Base` added extra rooms/controls (practice hall, visit hall, colophon, clickable jump ruler, prev/next buttons, keyboard slider, labeled wall section), while `v4` added depth and polish to briefed items (19 halls with empty-hall pacing, full CAD Blueprint with elevation & title block, 8 material codes, replacing 4 off-theme photos). `v4`'s perceived superiority came more from visual/finishing polish than from strictly more raw ideas.
3. **QA Edge-Case Blindness (Sub-View / Modal / SVG / Scroll Verification):**
   - *Observed:* `v4` proactively wrote `11` automated interaction checks (`horizontal scroll`, `map jump`, `blueprint`, `room select`, `reduced motion`, `1280/1920/2560` overflow) and inspected `44` images, yet still missed **horizontal overflow inside the open project modal**, **SVG bounding-box clipping/overlap in Blueprint mode**, and **scroll-track blank gaps / hall-counter desync** — then reported "no horizontal overflow" based only on the main view.
   - *Dataset / Collection Target:* Prioritize and collect `Opus 5.6` / `Fable 5.2` traces that explicitly inspect **interactive sub-states** (open modals, toggled blueprint/CAD tabs, SVG `getBBox()` vs `viewBox`, scroll container `scrollWidth > clientWidth` inside overlays, and visual verification after clicking every state) and catch + fix real clipping/overflow bugs before claiming clean verification.
   - *DPO / Eval Target:* Use `v4`'s false-clean verification claims (checking only root viewport while modal overflows) as negative (`rejected`) examples if running Stage 2 DPO/RPO.
4. **System-Level Conceptual Invention & Custom Asset Synthesis (Gap vs `Opus 5.6`):**
   - *Observed:* `v4` extended the brief well at the component/editorial level (baseline-aligned hero typography, 19-hall parallax + empty halls, full CAD Blueprint sheet with title block, local contact-sheet photo curation, procedural SVG textures), whereas `Opus 5.6 xHigh` unified the entire site under a single physical/geological thesis (134 m corridor with live camera FOV cone, `-32 m` borehole with CAD soil hatches + lamp angle slider, height-proportional index datum `4.2–22 m`, and bespoke 3D path-traced renders paired with pixel-aligned CAD wireframes instead of stock photography).
   - *Dataset / Collection Target:* Collect additional `Opus 5.6 xHigh` / `Fable 5.2` sessions demonstrating **end-to-end conceptual synthesis & bespoke procedural/rendered asset creation** (e.g., generating custom procedural/3D/SVG/Canvas assets tightly coupled to the domain thesis rather than falling back to stock photo grids, and verifying semantic match between every image and its caption/architecture).
5. **3D Voxel Session (`Voxel Pangoda v4` vs `Base Voxel Pangoda 2 & 3`, Deepseek Harness, Logged 2026-12-27):**
   - *Confirmed `v4` gains:* Overthinking and code-drafting dropped substantially vs Base 3 (`avg think 3,868c -> 1,738c`, `max 114,392c -> 34,996c` [3.3× lower], `p90 8,191c -> 4,055c`, code-line share `39% -> 21%`, read-only median `946c -> 378c`), `0` boolean arg errors (vs `2` each in Base 2/3), `0` CJK/Vietnamese leaks (vs `2/1` CJK + Vietnamese leak in Base 3), and strong engineering upgrade (offline Node pre-baker `gen.js` -> `build.js` -> single `2.34 MB` offline HTML running `~200k` voxels at `278 fps`, plus polished serif HUD).
   - *Observed failure modes to target in `v5` / DPO:*
     1. **Brainstorming / List-Enumeration Loop (distinct from Claude narrator loop):** At Steps 27 and 29 (`5.3k` chars each, `jac=1.0`, terminated by thinking-cap), when chasing a numeric target (`~200k` voxels), `v4` entered a repetitive bullet-list loop (`"- Add a row of X? No."` repeated across steps). Extend Tier 1 deterministic loop detection and DPO `rejected` examples to catch **repetitive bullet/list-enumeration loops** in addition to `"I'm ...ing"` narrator runs.
     2. **Delayed Visual Feedback & Low Parallelism (`first_visual = Step 52`, `Parallel = 5.1%`):** Iterated blindly on numeric voxel counts in Node for 51 steps before opening Chrome, missing compositional hero issues (foreground sakura canopy occluding the koi pond & red bridge, white voxel cloud merging into the pagoda spire tip, and minor HUD vs counter mismatch `200,265` vs `195,659`). Reinforce **"render early, inspect visually early, then iterate"** in 3D/procedural training traces.
6. **3D Voxel Session (`Voxel Medieval Windmill & Canal Village v4`, Deepseek Harness, Logged 2026-12-27):**
   - *Observed:* Completed in `43` steps with `0` errors, `read_image=19` (first visual check moved up to **Step 10**), `Parallel = 35.7%`, `med think 150c`, `RO-think 123c` — confirming crisp tool execution and early visual checking.
   - *Remaining gap & eval caveat:* Still emitted a single **`35,903c` (`38%` code-drafting)** thinking block right before `todo_write` at Step 5, reinforcing Priority Tier A's focus on heavy planning / large-write turns. **Caveat:** this task appears in `v4/train.jsonl` (`7` examples), so it is an in-distribution sanity check rather than an unseen holdout.

---

## 9. Complete Measurement & Telemetry Audit (Closing Every Blind Spot Before `v5` Training)

Direct audit of `train/run_lora.py`, `train/chat_mask.py`, `eval/harness_eval.py`, `eval/judge.py`, `eval/repetition.py`, and `docs/reports/2026-12-27-round-2g-run-h100-nvl.md` (2026-12-28) identified **12 concrete telemetry gaps** that MUST be instrumented for `v5`:

### A. Training & Loss Telemetry (`train/run_lora.py` + `train/chat_mask.py`)
1. **Separate `val_loss_thinking` (alongside existing `val_loss`):**
   - *Gap found:* `run_lora.py:121` evaluates `rows(args.val, None)`, masking 100% of `<think>` tokens so `val_loss` never reflects reasoning convergence.
   - *Requirement:* Keep existing `val_loss` untouched for apples-to-apples comparison vs `v4` (`1.4523 -> 1.0664`), AND log **`val_loss_thinking`** (loss on `<think>` labels only) plus **`val_loss_tool_call`** vs **`val_loss_visible`**.
2. **Dual `val_loss_thinking_raw` vs `val_loss_thinking_guided` (Avoiding Off-Policy Val Trap):**
   - *Gap found:* `val.jsonl` holds original Claude summarized thinking (since `val` is excluded from `all_train`). Measuring `val_loss_thinking` ONLY against raw `val.jsonl` will falsely penalize `v5` for abandoning `"I'm ...ing"` summarizer style!
   - *Requirement:* Pass a small held-out `val` subset (`~40–60` examples, NEVER trained on) through the exact same `v5` rewrite pipeline and log **both** `val_loss_thinking_raw` (drift from summarizer) and **`val_loss_thinking_guided`** (true generalization on clean direct reasoning).
3. **Full-Val Slice & Modality Breakdown (`val_loss_by_slice` + `val_loss_multimodal` vs `val_loss_text_only`):**
   - *Gap found:* `run_lora.py:121` subsamples `[::3]` (`81 / 242` examples) and emits only 1 blended scalar.
   - *Requirement:* At `eval_before` and `eval_after`, evaluate on **100% of `val.jsonl`** and break down loss by slice (`tool`, `recovery`, `planning`, `reasoning`, `language`, `trivial`) and modality (`multimodal` vs `text_only`).
4. **Training-Side `[REASON]` vs `[ACT]` Split (`train_loss_thinking`, `train_loss_action`, `thinking_token_share`):**
   - *Gap found:* Under `max_thinking_chars: null`, blended `train_loss` hides whether long `<think>` tokens drown out `[ACT]` gradients (SAD `arXiv:2505.13820`).
   - *Requirement:* Log `train_loss_thinking`, `train_loss_action`, `thinking_token_share` (% of taught labels in `<think>` vs `[ACT]`), and `grad_norm` per step in `report.json`.

### B. Inference, Loop & Behavioral Eval (`eval/harness_eval.py` + `eval/judge.py`)
5. **Multi-Detector Loop Suite (Currently 0 Loop Detectors in `harness_eval.py`):**
   - *Gap found:* `harness_eval.py` never calls `eval/repetition.py` and has zero loop metrics; `eval/repetition.py` only catches exact 40-char verbatim repeats.
   - *Requirement:* Add all 5 loop metrics to `harness_eval.py` & `eval/judge.py`:
     - `exact_sentence_loop_rate` (`sentence_repeats.top >= 3`)
     - `para_jaccard_loop_rate` (`max_para_jaccard >= 0.45`)
     - `narrator_prefix_run_rate` (`>= 3` consecutive `"I'm ...ing"` / `"Now I'm"` paragraphs)
     - `list_enumeration_loop_rate` (catches `"- Add a row of X? No."` brainstorming loops from `Voxel Pangoda v4`)
     - `low_unique_4gram_rate` (`unique_4gram_ratio < 0.55`) + `narrator_voice_pct`
6. **Mental Code-Drafting Share (`thinking_fenced_code_rate` + `thinking_code_line_pct`):**
   - *Gap found:* `harness_eval.py` tracks `first_write_thinking` length only, missing mid-session whole-file CSS/JS drafting inside `<think>` (`25,496c`, `95%` CSS in `STRATA v4`).
   - *Requirement:* Track `thinking_fenced_code_rate` and `thinking_code_line_pct` globally and on `build` / large-write turns.
7. **Full Non-EN / Non-TH Script Leak Coverage:**
   - *Gap found:* `harness_eval.py:37` checks only Han/Kana/Hangul (`CJK_RE`) and Latin-ext inside Thai; misses Persian/Arabic (`دریافت`, `خانه`) and Cyrillic (`рядом`) leaks observed live in Stage 1.
   - *Requirement:* Track all unexpected scripts (`han_cjk`, `kana_jp`, `hangul_kr`, `arabic_persian`, `cyrillic`, `vietnamese`) with theme-aware exclusion.
8. **Multimodal (Vision) Eval Category (`vision_qa` / `multimodal_replay`):**
   - *Gap found:* `harness_eval.py` has **0** image-input tests (`run_replay` does not pass `m["images"]` to `chat()`), leaving the native VL pathway completely unmeasured.
   - *Requirement:* Add multimodal replay + curated UI-defect visual QA probes (modal horizontal overflow, SVG clipping/overlap, visual occlusion) to verify the model spots real visual bugs instead of falsely claiming clean verification.
9. **Long-History DSH Replay Loop Probes (`12` Known Triggers):**
   - *Gap found:* Synthetic tasks stop at `14` turns / `6,000` tokens and miss the `11/12` DSH replay loop triggered by long prior `<think>` history.
   - *Requirement:* Run all `12` DSH replay loop probes under both greedy (`temp=0`) and production sampling (`temp=1.0, top_p=0.95, top_k=20, min_p=0.01`); require `0/12` loops.
10. **Strict Tool-Argument Type Validation & Agentic Discipline:**
    - *Gap found:* `harness_eval.py:224` validates tool parameter *key names* only (`set(a) <= known[n]`), not JSON value *types* (e.g. string `"true"` vs boolean `true`), and does not track `parallel_call_rate` outside `replay` or `first_visual_step` on build tasks.
    - *Requirement:* Add JSON-schema value-type checking (`bool`/`int`/`str`/`array`), global `parallel_call_rate`, and `first_visual_step` / interactive sub-view QA checks on build evals.

### C. Post-Merge & Quantization Integrity (`train/merge_lora_gguf.py`)
11. **Pre-Merge PEFT vs Merged GGUF Parity Probe:**
    - *Gap found:* `2026-12-27-round-2g-run-h100-nvl.md:62` noted tensor layout inside GGUF (`attn_qkv_gate` ordering) was assumed from Unsloth's export rather than functionally verified.
    - *Requirement:* Run a 10-prompt greedy output / top-1 token agreement check between the PEFT adapter (before merge) and the merged GGUF served in `strata.exe` to rule out silent merge/layout corruption.

### D. Distillation Pipeline Calibration (`v5` Stage 1/2/3)
12. **Cross-Model / Human Spot-Check Calibration Against Judge Self-Bias:**
    - *Gap found:* Because `opencode-go/deepseek-v4.1-flash` powers both Stage 1 and Stage 3B Judge, self-preference bias must be bounded empirically.
    - *Requirement:* Audit `30–50` stratified Stage 3B verdicts (including borderline `6–8` scores and Stage 2 `v4` rewrites) via an independent model or manual review (`>= 85–90%` agreement on Pass/Fail and `premise_coverage == 3`), plus record Stage 2 length/retention histograms and DPO pair composition (`loop` vs `missing_point` vs `style`).

