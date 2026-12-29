# ADR 0001: Teacher Selection, Progressive Reasoning Filter, and Two-Stage Training Strategy

- **Status:** Accepted (pre-4 Gemini exclusion and Gemini 4 tier order amended by [ADR 0002](0002-pre4-gemini-language-only.md); fixed-model adaptive Tier mapping superseded in part by [Adaptive Thinking Tier Policy](../research/adaptive-thinking-tier-policy.md), 2026-12-29)
- **Date:** 2026-12-22
- **Area:** Data Curation, Model Architecture & Training Pipeline
- **Related artifacts:** `configs/filter_rules.yaml`, `scripts/01_audit_logs.py`, `docs/audit_report.md`, `PRODUCT.md`, `docs/superpowers/plans/2026-12-22-minosft-master-plan.md`

## Context

MinosFT adapts `Qwen4-35B-A3B` (MoE: 35B total parameters, 3B active) into a disciplined local coding/agentic model across DeepSeek Harness, OpenCode Browser, `Strata-xeno`, and `xeno-skills`. Empirical inspection of on-policy `Qwen4-35B-A3B` sessions inside the local DeepSeek Harness archive (16 sessions, 263 assistant messages, 259 with `<think>`) revealed the exact failure modes the base model exhibits:

- **Severe overthinking & self-check loops:** `Qwen4-35B-A3B` averages **5,712 thinking chars/turn**, with **73** turns exceeding 4,000 chars, **34** exceeding 10,000 chars, and **42 redundant self-check loops (16.2%)** — including a single 16,775-char thinking turn in a MinosFT session.
- **CJK character leakage:** Even on Thai/English tasks, `Qwen4-35B-A3B` leaked CJK characters in **2 thinking blocks** and **7 outputs** across 263 messages. Excluded teacher families in the same archive leaked far worse (`deepseek-v4.1-flash`: 144 CJK thinking / 46 CJK output, 295 loops; `Qwen3.8-Flash-Next-Strata`: 30 CJK thinking / 18 CJK output, 88 loops).
- **Multi-source teacher asymmetry:** The read-only audit (`docs/audit_report.md:8-25`) plus deep reconnaissance across 4 verified local sources (`1,409` files, `4,493.84 MB`, `100,676` raw allowed lines, `76,584` tool calls, `314` recovery sessions) showed that no single teacher source covers every target skill:
  - `antigravity` (Gemini 4 family, `29` allowed sessions) delivers **33.0% parallel tool-call batching** (`988 / 2,998` turns with `>= 2` tool calls), **438 deep progressive reasoning turns** (`> 600` chars, only `0.1%` loop rate), and **2,824 / 3,015** turns following Thai prompts with **948 natural Thai output turns** and `0` CJK in thinking.
  - `claude` (Opus/Sonnet, `52,557` assistant turns deduplicated by `message.id` vs `96,015` raw streaming lines in `docs/audit_report.md:11`) delivers the highest **Error Recovery** signal (`302` recovery sessions, `1,380` tool errors), `3,516` parallel `tool_use` turns (`6.69%`), `12,590` Thai-prompt turns (`24.0%`), **`5,348` Thai assistant outputs** (excluded as Thai prose due to literal translationese), and ultra-low CJK leakage (`5` thinking / `2` output), but **0** thinking blocks over `600` chars (`50,332` empty, `2,070` in `100–600` chars).
  - `codex` (GPT-5.6 / GPT-6, `518` allowed sessions) contributes dense CLI/exec trajectories (`21,263` tool calls, `101` Thai-prompt sessions, **`2,912` Thai assistant outputs** excluded as Thai prose, `0` CJK in thinking / `8` in output), with short reasoning summaries (`601+` chars: only `12` turns).
  - `opencode` (SQLite DB, strictly filtered to `gpt-5.6-sol` and `gpt-5.6-luna`) contributes `161` allowed turns (`267` tool calls, `3` recovery sessions) out of `12,299` assistant turns. Legacy `message`/`part` tables capture 100% of allowed teacher turns; `session_v2` contains only `2` exclusive sessions, both `deepseek-v4.1-flash`.
- **Hardware & disk envelope:** Local training targets dual consumer GPUs — RTX 4070 Super (`12,282 MiB`) + RTX 5060 Ti (`16,311 MiB`, combined `28,593 MiB` / ~`27.9 GiB` VRAM) and `48 GB` DDR5 RAM (`47.7 GiB` usable) — with `unsloth_studio` already providing `torch 2.10.0+cu130`, `transformers 5.5.0`, `peft 0.18.1`, `trl 0.23.1`, `accelerate 1.14.0`, `bitsandbytes 0.50.2`, and `unsloth 2026.8.22`. Currently `Qwen4-35B-A3B` is GGUF-only on disk and free space is constrained (`21.19 GB` on `C:`, `1.53 GB` on `D:`).

## Decision

### 1. Five Core Optimization Goals

MinosFT optimizes and evaluates `Qwen4-35B-A3B` against five non-negotiable goals simultaneously (`README.md:9-26`, `PRODUCT.md:33-41`):

1. **Tool-first & iterative execution + parallel tool batching:** Invoke real tools (`write -> observe -> edit -> verify`) instead of simulating execution in `<think>`, and batch independent tool calls (`len(tool_calls) >= 2`) in a single turn.
2. **Adaptive Reasoning (3-tier calibration):**
   > **Superseded in part (2026-12-29):** fixed-model Tier mapping and absolute chat-length calibration here are historical; the current policy is [Adaptive Thinking Tier Policy](../research/adaptive-thinking-tier-policy.md) — task-demand **T0–T3 per assistant turn**, dynamic escalation/de-escalation, **effort as a ceiling/trigger** (easy work stays short even at High/xHigh), no fixed teacher per Tier, and evidence-derived envelopes rather than a single global length target.
   - **Tier 1 — Trivial prompts** (e.g., `"สวัสดี"`, short factual/acknowledgment turns): empty or `< 50` chars `<think>`.
   - **Tier 2 — Routine tool calls:** concise `100–600` chars `<think>` stating intent and emitting the tool call.
   - **Tier 3 — Complex planning / architecture:** unrestricted progressive planning depth (`max_thinking_chars: null`) with zero redundant self-check loops.
3. **Error Recovery:** When a tool returns `is_error` or a non-zero exit code, read the actual error output, diagnose, patch, and verify to pass.
4. **Zero CJK Leakage & Thai Prose Source Policy:** `0%` unexpected CJK characters in Thai/English `<think>` and final outputs, and natural Thai assistant prose sourced **exclusively from Gemini 4 (`antigravity`)**.
5. **No Regression on Base Reasoning:** Preserve `Qwen4-35B-A3B` baseline reasoning accuracy and avoid spurious tool calls on non-tool prompts.

### 2. Teacher Selection, Tier Weights, and Permanent Exclusions

Implemented declaratively in `configs/filter_rules.yaml:7-85` and enforced by `is_model_allowed()` (`scripts/01_audit_logs.py:49-69`):

| Source | Rebalance Weight | Allowed Models & Tier Weights | Primary Contribution |
| :--- | ---: | :--- | :--- |
| `antigravity` | `2.00` | `gemini-4-neon-*` (**1.5**) > `gemini-helium-*` / `gemini-4-helium-*` (**1.0**) > `gemini-4-hydrogen-*` (**0.6**) | **Sole approved source for Thai prose (`948` Thai outputs)**, parallel tool batching (`33.0%`), Tier 3 progressive reasoning |
| `claude` | `1.50` | `claude-opus-*`, `claude-sonnet-*` (project weights: `mip-research`/`Dynamic-KVCache` `0.45`; `OrionFX`/`Lynos` `1.4`; `Agentic-Management` `1.5`; `xeno-skills` `1.6`) | Error recovery (`302` sessions), iterative edits, English technical / tool-call turns (**Thai prose excluded**) |
| `codex` | `1.00` | `gpt-6*`, `gpt-5.6-*` | Dense CLI/exec tool trajectories and English technical summaries (**Thai prose excluded**) |
| `opencode` | `1.00` | `gpt-5.6-sol`, `gpt-5.6-luna` (legacy `message`/`part` tables only) | Additional clean GPT-5.6 tool-use / English technical turns (**Thai prose excluded**) |

**Thai Prose Source Policy (`configs/filter_rules.yaml` `language_policy`):**
- **Allowed Thai prose source:** `antigravity` (Gemini 4 family: `Neon 1.5 > Helium 1.0 > Hydrogen 0.6`, **`948` clean Thai output turns**).
- **Excluded Thai prose sources:** `claude` (**`5,348` Thai outputs**), `codex` (**`2,912` Thai outputs**), and `opencode`. Claude and GPT Thai prose reads like stiff, literal English translation and degrades Thai fluency. These three sources are retained strictly for **tool-call execution, English technical prose, and error-recovery turns**; any assistant prose block containing Thai script (`\u0e00-\u0e7f`) from `claude`, `codex`, or `opencode` is dropped in `scripts/02_redact_normalize.py` and `scripts/03_filter_rebalance.py` (while pure tool-call / code-only turns remain eligible).

**Permanent exclusions (`global_model_denylist`, `configs/filter_rules.yaml:7-20`):**
- `DeepSeek` (`deepseek*`) — severe CJK leakage (`144` thinking / `46` output in `.dsh`) and overthinking loops (`295`).
- `GLM` (`glm*`, `*glm*`) — excluded from all teacher distillation.
- `Qwen3.8` (`qwen3.8*`, `qwen38*`) — overthinking (`qwen3.8-27b-fp8` averages `8,480` thinking chars) and CJK leakage.
- Free/experimental/unverified models (`space-bunny*`, `muse-spark*`, `kimi*`, `<synthetic>`, `<unknown>`).
- Pre-Gemini-4 models (`gemini-1*`, `gemini-2*`, `gemini-3*`). All `2,366` Antigravity `<unknown>` `PLANNER_RESPONSE` turns are dated `2026-07-01` to `2026-11-13` with no neighboring Gemini 4 model (except 5 turns in 1 mixed file) and remain excluded.
- `gemini_cli` source stays `enabled: false` (`configs/filter_rules.yaml:79-85`): all `5,102` local files are `a2a-serv` metadata with `0` chat sessions.
- OpenCode `session_v2` is **not** ingested: it adds `0` new allowed teacher turns (`2` exclusive sessions are both `deepseek-v4.1-flash`).
- Local trace archives containing `DeepSeek-R1` (`otsci_records.json`, `openr1_records.json`, and the `DeepSeek-R1` subsets of `s1k_records.json` / `omr_records.json`) are excluded from teacher SFT. The `Gemini-thinking` subset of `s1k_records.json` must stay excluded until its Gemini major version is confirmed `>= 4`.

**Schema rule for downstream normalization (`scripts/02_redact_normalize.py`):**
- Deduplicate Claude Code streaming records by `message.id` before counting turns, batching parallel `tool_use`, or weighting samples (currently `scripts/01_audit_logs.py:259-270` counts raw assistant lines).
- DeepSeek Harness (`.dsh/sessions`, `231` `.zstd` files) is designated strictly as a **rejected/negative preference pool** and **evaluation task archive** — never as an SFT teacher source.

### 3. Progressive Reasoning Quality Filter (No Flat Length Cap)

Implemented in `configs/filter_rules.yaml:90-102` and `analyze_thinking_quality()` (`scripts/01_audit_logs.py:72-113`), plus `count_redundant_tool_calls()` (`scripts/01_audit_logs.py:116-125`):

- **`max_thinking_chars: null`:** Never truncate or drop legitimate long progressive plans by raw length.
- **Loop detector (triggers only when `char_count >= 300`):** Drop or route to rejected pool if `self_check_markers_per_1k_chars > 2.5` (`wait`, `actually`, `hold on`, `double-check`, `re-check`, `check again`, `wait a second/moment`) **or** `unique_4gram_ratio < 0.55`.
- **Redundant tool-call penalty:** Flag/drop consecutive identical `(tool_name, args)` calls without intervening state changes.
- **CJK leakage filter & Thai prose gate (enforced in `02_redact_normalize.py` / `03_filter_rebalance.py`):** Detect Unicode CJK Unified Ideographs (`\u4e00-\u9fff`, `\u3400-\u4dbf`) inside Thai/English assistant `<think>` and output turns where the user prompt is not CJK. Drop tainted teacher turns from SFT; retain tainted `.dsh` turns as rejected examples for Stage 2 preference optimization. Independently drop assistant prose containing Thai script (`\u0e00-\u0e7f`) when `source in {claude, codex, opencode}` so natural Thai output style is distilled solely from Gemini 4 (`antigravity`).
- **Bloat truncation (`configs/filter_rules.yaml:105-116`):** Cap oversized `tool_result` blocks at `20,000` chars using `head_tail_errors` (`8,000` head + `8,000` tail + preserved error lines), drop `base64` images, and drop `progress` / `file-history-snapshot` / `api-request-blob` / `api-request-shape` records.

### 4. Two-Stage Training Strategy

- **Stage 1 — Conservative QLoRA SFT (mandatory baseline):** Train a low-rank, conservative learning-rate 4-bit QLoRA adapter on `Qwen4-35B-A3B` using a **5-Part Balanced Data Mix**:
  1. Tool-first & parallel batching (`40%`)
  2. Error recovery (`20%`)
  3. Complex progressive planning (`15%`)
  4. Trivial-prompt calibration (`10%`)
  5. Pure Reasoning Anchor (`15%`)
  Conservative rank/LR plus the `15%` anchor and `10%` trivial calibration prevent catastrophic forgetting and eliminate overthinking on short prompts without destroying reasoning depth.
- **Stage 2 — Optional On-Policy DPO / ORPO (gated by Stage 1 eval):** Run preference tuning *only* if Stage 1 evaluation still exhibits residual self-check loops, overthinking on trivial/routine turns, or non-zero `cjk_leakage_rate`. Pairs combine **chosen** teacher responses (from `antigravity` / `claude` / `codex`) with **rejected** real local failure traces from `.dsh/sessions` (prioritizing on-policy `Qwen4-35B-A3B` loops/CJK leaks, supplemented by `Qwen3.8` and `DeepSeek` loop/CJK failures).

## Alternatives Considered

1. **Naive `<think>` stripping (rejected):** Removing `<think>` blocks breaks multi-step planning and error diagnosis (`PRODUCT.md:23`), turning `Qwen4-35B-A3B` into a brittle guesser.
2. **Flat thinking length cap (e.g., `max_thinking_chars: 2000`) (rejected):** Cuts off valid Tier 3 architecture and debugging plans while failing to catch short repetitive loops (300–1,500 chars) or CJK leakage.
3. **Claude-only dataset (rejected):** Deep reconnaissance proved Claude Code logs contain `0` thinking blocks over `600` chars (`source-scout` #16), starving Tier 3 progressive reasoning and cutting parallel batching density (`6.69%` vs Antigravity's `33.0%`).
4. **Ingesting DeepSeek / GLM / Qwen3.8 teacher logs for higher volume (rejected):** Directly injects the exact failure modes MinosFT exists to eliminate (`deepseek-v4.1-flash`: `144` CJK thinking leaks and `295` loops; `qwen3.8-27b-fp8`: `8,480`-char avg thinking).
5. **Full-weight fine-tuning as baseline (rejected):** Exceeds the local `27.9 GiB` dual-GPU + `48 GB` DDR5 budget and carries high regression risk before LoRA signal is proven (`PRODUCT.md:25`).
6. **Direct DPO/ORPO skipping SFT (rejected):** On-policy `Qwen4-35B-A3B` lacks sufficient clean parallel-batching and Thai progressive examples in `.dsh` alone; SFT must first teach the target distribution.

## Consequences

- **Positive:**
  - Clean, evidence-backed separation between **teacher SFT sources** (`antigravity`, `claude`, `codex`, `opencode`), **rejected preference pool** (`.dsh/sessions`), and **held-out eval benchmarks** (`MathArena`, `AIME_1983_2024`, `olympiadbench`, `RULER`).
  - Zero ambiguity on Gemini 4 tier weighting (`Neon 1.5 > Helium 1.0 > Hydrogen 0.6`) and excluded families, locked in `configs/filter_rules.yaml` and covered by `tests/test_audit_logs.py`.
  - Safe path toward `0%` CJK leakage and calibrated 3-tier reasoning without sacrificing complex planning depth.
- **Negative / Risks & Mitigations:**
  - **Small `antigravity` session count (`29` allowed sessions; `948` Thai outputs):** High rebalance weight (`2.0`) and sole-source Thai prose ownership risk overfitting individual prompt styles. *Mitigation:* cap per-session repetition, apply Gemini 4 tier weights (`Neon 1.5 > Helium 1.0 > Hydrogen 0.6`), diversify English tool/parallel examples with Claude's `3,516` parallel `tool_use` turns, and keep Thai calibration prompts concise and varied.
  - **Claude streaming `message.id` duplication:** Without deduplication in `scripts/02_redact_normalize.py`, Claude turns would be double-counted (`96,015` vs `52,557`). *Mitigation:* enforce `message.id` grouping before serialization and add a regression test.
  - **Pure Reasoning Anchor sourcing:** Most local reasoning trace files are `DeepSeek-R1`-derived (excluded). *Mitigation:* generate or curate allowed-teacher verified solutions against cached `MathArena`/`AIME`/`olympiadbench` prompts (or self-verified non-looping `Qwen4-35B-A3B` correct traces) before Stage 1 training.
  - **Local disk blocker:** Current free space (`21.19 GB` on `C:`, `1.53 GB` on `D:`) blocks downloading HF `Qwen4-35B-A3B` safetensors. *Mitigation:* Gate Phase B on freeing `60–80 GB` locally (or switching training to remote GPU storage) — tracked in the master plan.

## Amendments

- **2026-12-25 — Claude Fable is a teacher (#53).** `claude-fable-*` joins the `claude` allowlist with a tier weight of `1.5` over Opus and Sonnet. It was left out when there was little Fable data. The developer wants it most, as the top model, and Claude Code now keeps thinking summaries in its logs (`showThinkingSummaries`), so new Fable sessions carry thinking. The table above is left as decided on the day.
- **2026-12-25 — the per-session cap is `0.06` (#49).** Raised from `0.03` to keep more of Claude's recorded thinking, which is the first thing the dataset must teach. The cost, accepted by the developer: the three largest sessions hold 19.7% of the selection, up from 10.3%.
- **2026-12-26 — Opus 5.5 is a protected teacher too (#73).** The developer decided that Fable 5.2, Opus 5.6 and Opus 5.5 are the main teachers of behaviour, so all of a long task is used, however long it is. The per-session cap of #49 and the per-prompt cap no longer apply to any of the three. Its Thai prose stays out, and `max_off_share` still bounds the examples without thinking.
- **2026-12-26 — a turn with CJK leakage is untaught context, not dropped (#74).** One quoted sign or test value removed a whole turn with its calls and results, so later turns acted on work the example never showed. The turn is now shown and never taught, so the `0%` target for taught text holds.
- **2026-12-26 — the loop detector counts a short thought as 1,000 characters (#72).** The density alone made one "wait" in 300 characters a loop: 43 of 55 dropped turns held one or two such words.
- **2026-12-25 — GPT is dropped; the teachers are Claude and Gemini 4 only (#57, PR #58).** `codex` and `opencode` are `enabled: false` and `gpt-*` is in the global denylist. In `processed_r2g` they were 8.6% of the tokens (`codex` 692,289 and `opencode` 62,387 of 8,757,280, measured from the folder on disk) with almost no readable thinking, and they mixed a third tool style into the set. The body above (Codex and OpenCode as teachers) is left as decided on the day.
- **2026-12-25 — Opus 5.6 stands beside Fable 5.2, both at tier weight `2.0`, and their Thai prose is allowed (#57, PR #58).** `thai_prose_allowed_models` names `claude-fable-*` and `claude-opus-5-6*`; Thai prose of every other Claude model stays out. This replaces "Thai prose only from Antigravity" in the body and the weight `1.5` of the amendment above.
- **2026-12-25 — the reasoning anchors are answers by Opus 5.6, not by Qwen4 itself.** 144 were written, and 109 are in `processed_r2g_v2`, counted in the `trivial` slice; the option of self-generated `Qwen4-35B-A3B` traces in the body is not used.
- **2026-12-26 — Thai thinking of Fable 5.2 and Opus 5.6 is taught as written (#72, #78).** The developer decided that thinking with Thai text passes in full for these two. Only the Thai thinking of Opus 5.5 and Sonnet is replaced by its stored English translation, written into the sessions before `03` judges them.
- **2026-12-26 — thinking is taught from Claude only; Gemini 4 is language data (#86).** The developer wants no reasoning from any teacher but Claude, and allows Gemini 4 for language. `examples.thinking_models` is `claude-*`: the thinking of any other model is never taught or shown, its prose answers without tools are taught with reasoning effort `off`, and its tool-use examples are left out of the set. This replaces the earlier use of Gemini 4 for progressive planning and of Carbon thinking for multi-step planning. Cost, accepted with the decision: the real work recorded on Antigravity, 22.1% of the tokens of `processed_r2g_v2`, is not taught. Kept, by the developer's word of the same day: the English translations of the Thai thinking of Opus 5.5 / Sonnet, whose wording Gemini Neon wrote and whose reasoning is Claude's (365 taught turns of `processed_r2g_v3`). In `processed_r2g_v3`, 108 of the 144 anchors are selected.
- **2026-12-26 — a tool-use example is selected by what it teaches for its size, with one session limit for every model (#80).** A tool-use example needs thinking and at least 0.3 taught characters per token, and a session keeps its best 10. The protected teachers are under this limit, so "all of a long task is used, however long it is" in the amendment of #73 no longer holds; they stay exempt from the per-prompt limit, the session share and the single-step cap. The slice shares in the body (and 45/25/15 in the rules file) no longer set the size of the tool-use slices: the built set is recovery 49%, planning 43%, tool 6%. The developer asked for a small set of the highest quality; the first build of the day had 45% of 44.3M tokens in seven sessions.
