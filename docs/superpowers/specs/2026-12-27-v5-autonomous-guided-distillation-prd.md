# PRD: MinosFT v5 Autonomous Blind-Roleplay Guided Self-Distillation System

- **Date:** `2026-12-27`
- **Status:** `LIVING`
- **Owner:** MinosFT Pipeline
- **Related Plan:** [2026-12-27-v5-guided-self-distillation-plan.md](../plans/2026-12-27-v5-guided-self-distillation-plan.md)
- **Implementation Entrypoint:** `scripts/06_guided_thinking_rewrite.py` (`scripts/v5_distill/`)

---

## 1. Problem Statement & Motivation

`Round 2g v4` (`data/processed_r2g_v4`: `1,915` examples, `16.4M` tokens, `1,598` images) successfully transferred tool-use discipline, early visual verification, cross-harness subagent generalization, and editorial design taste to `Qwen4-35B-A3B`. However, empirical evaluation (`STRATA`, `Voxel Pangoda v4`, `Voxel Medieval Windmill & Canal Village v4`, and Claude's 40-trial benchmark + DSH replay audit) exposed three structural bottlenecks tied directly to the training data:

1. **Summarized Thinking != Raw Chain-of-Thought:** Recorded `<think>` traces from `Opus 5.6` (`2,810` unique turns) and `Fable 5.2` (`624` unique turns) are produced by a secondary summarizer (`display: "summarized"`). They exhibit heavy third-person/status-narration phrasing (`53.6%` / `51.1%` open with `"I'm <verb>ing"`), `0/2,989` code blocks, and long consecutive narrator runs (`266` runs of `3+`, `85` of `5+`, `16` of `10+`), including `1,444` taught + `524` context period-ending `"Still writing ... ."` / `"Writing ... ."` lines.
2. **Mid-Session Mental Code-Drafting Fallback:** While `v4` cut turn-1 overthinking (`1,277c -> 401c`) and code drafting (`39% -> 17%`), large mid-session writes still regressed to Base-style whole-file drafting (`25,496c`, `95%` CSS on `STRATA`; `35,903c` before `todo_write` on `Windmill`). Because those exact large-write turns in `v4` contain only status narration instead of architectural pre-write reasoning, simply deleting status lines risks pushing the student further back toward Base drafting — those turns must be **reconstructed into clean reasoning** and **rewritten on-policy**.
3. **Off-Policy Distribution Mismatch & Loops:** Training directly on off-policy summarizer prose triggered narrator loops (`11/12` DSH replays) and brainstorming list-enumeration loops (`"- Add a row of X? No."` in `Voxel Pangoda v4`). Moving `<think>` into Base `Qwen4-35B-A3B`'s own on-policy distribution while preserving 100% of the Teacher's engineering knowledge eliminates the distribution gap (STaR `arXiv:2203.14465`, Self-Distillation `arXiv:2402.13669`, Mind the Gap `arXiv:2509.15157`).

---

## 2. Core Product Goals & Non-Negotiable Requirements

### 2.1 Non-Negotiable Requirement: Strict Teacher Blindness & In-Character Roleplay
> **Hard Product Constraint:** The Stage 1 Teacher MUST NEVER know that the session came from itself, from Claude Code, from Anthropic, or from a fine-tuning/distillation dataset.

Instead of asking a model to "expand Claude's summarized thinking for fine-tuning", Stage 1 operates under **4-Layer Identity Isolation**:

1. **Layer 1 — Strict In-Environment Sandbox Lock (when running via headless CLI):**
   - **Teacher MUST NEVER leave its isolated environment** and may use **ONLY the exact causal session context (`[turn 1 .. turn t-1]` + turn images + turn action/notes) from that run**:
   - Spawned inside a freshly created, empty neutral temporary directory (never inside the training repo; zero `--add-dir`).
   - Launched with `--print`, `--restricted`, `--safe-mode`, `--tools ""`, `--strict-mcp-config`, `--mcp-config '{"mcpServers":{}}'`, `--no-chrome`, `--disable-slash-commands`, `--no-session-persistence`, `--permission-prompts none`, `--system-prompt-snapshot off`, and a completely replaced neutral `--system-prompt` (zero built-in tools, zero shell/disk/web/MCP/browser access, zero `CLAUDE.md`, skills, hooks, plugins, or auto-memory).
2. **Layer 2 — Payload Sanitization (`BlindSessionSanitizer`):**
   - Direct audit of `data/interim/full_normalized_v7_translated.jsonl` (`385` `Opus 5.6` / `Fable 5.2` sessions) revealed thousands of raw identity markers before `03_filter_rebalance.py` runs: `.claude` (`3,938`), `Opus 5.6` (`3,807`), `Anthropic` (`2,119`), `Fable 5.2` (`1,728`), `Claude Code` (`672`), `mcp__claude-in-chrome__` (`611`), `CLAUDE.md` (`492`), `Claude-Session` (`428`), `MinosFT` (`73`), `mcp__claude-artifacts__` (`66`), plus `CLAUDE_CODE_*`, `claude-opus-*`, `claude-fable-*`, `claude-sonnet-*`, `claude.ai`, `Co-Authored-By`, `Claude-Creativity-Benchmark`, and `Claude-Data`.
   - Every outbound view sent to Stage 1 (and Judge/Calibration) runs through deterministic sanitization that neutralizes all brand/harness/model/repo markers into neutral workspace placeholders (`AGENTS.md`, `.agent/...`, `mcp__browser__`, `mcp__artifacts__`, `workspace`, `agent-model`, `coding-agent`, `project-repo`) while preserving whitelisted historical/domain nouns (e.g., `"Claude glass"`, `"Claude Monet"`, `"Claude Shannon"`).
   - **Data Integrity Rule:** Sanitization applies **only to the transient prompt view** sent to LLM providers; the underlying normalized session JSONL is untouched except for replacing accepted `<think>` blocks during `apply`.
3. **Layer 3 — First-Person In-Character Reverse-Explanation Framing:**
   - Stage 1 is cast strictly in first person (`"I"`) as **an autonomous software engineering agent currently working inside a live coding workspace at step `t`**.
   - Inputs provided to Stage 1:
     - Sanitized causal prefix `[turn 1 .. turn t-1]` (including real images up to `keep_images = 6`, compacted with `03`'s rules).
     - Turn `t`'s exact outgoing action (`tool_calls` and/or visible response).
     - Sanitized brief **decision notes** (originally the summarized trace, framed strictly neutrally as `"brief execution notes captured for this step"` — never `"Claude's summary"` or `"your previous thinking"`).
   - Task: Explain *backwards from the action and brief decision notes* **why** this exact move is the right engineering decision from the causal vantage point of `[1..t-1]` — reconstructing full concrete reasons, observations, constraints, and trade-offs, with zero status narration, zero whole-file code drafting, and zero hindsight leakage — plus emitting an atomic `key_points[]` checklist.
4. **Layer 4 — Pre-Flight Blindness Firewall (`assert_teacher_blind`):**
   - Runs deterministically on the **entire serialized outbound Stage 1 request** before every API/CLI invocation.
   - Any surviving forbidden identity or meta-distillation marker (`claude code`, `anthropic`, `opus 5`, `fable 5`, `sonnet 5`, `.claude`, `claude.md`, `claude-session`, `claude.ai`, `minosft`, `summarized thinking`, `distillation`, `fine-tuning`, `dataset`, or non-whitelisted `claude`) **hard-blocks the request**, logs the exact violation to `blindness_blocked.jsonl`, and prevents any leak from ever reaching the Teacher.

### 2.1.1 Zero-Injection Guardrail Fallback (Mode 1B Natural Dev Q&A -> Stage 1.5 DeepSeek Style Normalization)
- **Strict Policy:** If Mode 1A (`blind_roleplay`) triggers a safety guardrail or false-positive persona refusal, the pipeline **NEVER uses prompt injection, jailbreak framing, or adversarial retries**.
- **Mode 1B (`dev_qa_natural`):** Automatically falls back to a completely natural, transparent developer code-review question strictly within the same isolated session context (`[1..t-1]` + screenshots + action + brief notes): *"I'm the developer reviewing this step of the session log — using only the context available up to this step, could you explain why this engineering decision was made and list the key points?"*
- **Stage 1.5 (`deepseek-v4.1-flash` Style Normalization):** Because a natural Dev Q&A reply arrives in third-person / explanatory prose rather than live internal thinking, **`deepseek-v4.1-flash`** automatically converts the Dev Q&A explanation into crisp first-person (`"I"`) internal reasoning using clean Teacher reasoning style exemplars — preserving 100% of every engineering fact and `key_points[]` (followed by Context-Aware Non-EN/CJK Self-Review if flagged) before passing to Stage 2 Base `Qwen4-35B-A3B`.
- Tracked per turn in `stage1.jsonl` (`stage1_mode: "blind_roleplay" | "dev_qa_natural_deepseek_normalized"`) and aggregated in `summary.json`.

### 2.2 Lossless Foundation + Iterative Self-Distillation Rewrite via `Qwen4 v4` (Async Batch)
- **Stage 1 (PC Async Batch, `GPU 0%`, `opencode-go/deepseek-v4.1-flash`):** Reconstructs direct, crisp, no-fluff engineering reasoning + `key_points[]` across all `4,028` `train`-safe turns (`all_train`) with AIMD concurrency control (`4–24` slots), explicit `TimeoutExpired` jittered backoff, end-of-batch low-concurrency recovery passes (`--error-retry-passes 2`), and automatic Stage 1 Context-Aware Language Self-Review. *(Empirical 2026-12-27 update: Anthropic `Opus 5.6` gateway blocked transcript-to-reasoning requests under AUP; we do not bypass safeguards.)*
- **Stage 2 (Colab A100 80GB Single Batch, `0%` Local GPU — `Qwen4 v4`):** Runs **`Base Qwen4-35B-A3B` + `v4` LoRA adapter** (`STaR` iterative self-distillation) on the exported sanitized `stage2_batch_input.jsonl` + referenced images. Uses `v4` because its thinking is already `3.2×` shorter and far more direct than Base while sharing 100% of Base's MLP/MoE weights; any rare `v4` loops are blocked in `0 ms` by Tier 1 Gate and harvested as DPO `rejected` pairs. *(A100 80GB is 3–4× cheaper per batch than T4 because `Qwen4-35B-A3B` requires `29.3 GB` VRAM.)*
- **100% Lossless (`missing_points == []`):** Every observation, reason, trade-off, and decision in `stage1_reasoning` / `key_points[]` must be preserved.
- **Teacher Foundation Only (`invented_premise == false`):** May not invent a new base premise or alter turn `t`'s decision direction, **but MAY extend/deepen the reasoning along the foundation** with **no fixed upper length cap (`max_thinking_chars: null`)**, provided every paragraph advances the thought with zero looping or whole-file code simulation.
- **Clean Base Training Rule:** Final `v5` QLoRA training MUST start fresh from clean **Base `Qwen4-35B-A3B`** weights (NEVER stacked on top of `v4` weights).

### 2.3 Autonomous Verification, Multimodal Scoring, Language Self-Review & Calibration
- **Stage 3A — Tier 1 Deterministic Gate (`0 ms`):**
  - Substance floor (`len >= max(80, 0.50 * len(stage1))`, no upper cap).
  - Anti-copy check (`word_jaccard(base, stage1) < 0.85`).
  - Zero summarizer progress lines (`Still <verb>ing`, `Writing ...`) and zero runs of `>= 3` consecutive paragraphs sharing a 2-word narrator prefix (`"Now I'm"`, `"Still writing"`, `"I'm checking"`).
  - Zero loops or mental code drafting: `unique_4gram_ratio >= 0.55`, `self_check_markers_per_1k <= 2.5` (with 1,000-char floor), `max_para_jaccard < 0.45`, exact sentence-repeat check (`eval/repetition.py`), **brainstorming / list-enumeration loop detection** (`"- Add a row of X? No."`), and `0` fenced code blocks.
  - Zero prompt/meta leakage (`teacher`, `summary`, `guide`, `decision notes`, `key_points`, `rewrite`, `Claude`).
- **Context-Aware Non-EN / CJK Self-Review (No Blind Hard-Reject or Regex Stripping):**
  - Deterministic script scanner detects Chinese (Han) or other unexpected non-EN scripts (or non-TH/EN on the `432` Thai-thinking turns) in **both** Base `<think>` and Judge `feedback`.
  - When flagged, instead of blindly rejecting or stripping, the system sends the flagged text + task prompt context to **`deepseek-v4.1-flash`** for self-review:
    - If the script is **intentional per the prompt theme** (e.g., Japanese labels/copy for a Japanese landing page or ryokan), preserve it.
    - If it is an **unintentional language leak** (e.g., stray Chinese/Vietnamese reasoning tokens), the model revises its own text cleanly to remove the leak.
- **Stage 3B — Multimodal Judge (`deepseek-v4.1-flash` `1241`, `0–10` Rubric):**
  - Receives the actual images from `data/interim/images_v7/` (so all 3 stages are natively multimodal).
  - Scores `0–10` across 4 axes:
    1. `premise_coverage` (`0–3`, **Hard Gate: must be `3/3`** — `missing_points == []` & `invented_premise == false`).
    2. `progress_no_loop` (`0–3`, **Hard Gate: must be `>= 2/3`** — penalizes circular restatement, code simulation, and filler; zero penalty for length alone when every paragraph advances).
    3. `action_alignment` (`0–2` — converges cleanly on turn `t`'s exact action with zero hindsight).
    4. `style_and_depth` (`0–2` — explicitly separates valuable concise extension from roundabout verbosity).
  - **Autonomous Retry & DPO Harvesting:** Attempts scoring `< 7` or failing a Hard Gate are saved as `rejected` candidates and fed back to Base with targeted `feedback` (`max_retries = 3`). Every retry is rescored. Accepted `9–10` rewrites pair with failed `< 7` attempts into `dpo_pairs.jsonl`. Exhausted turns log cleanly to `fallback_queue.jsonl`.
- **Main Teacher Spot-Check Calibration:**
  - Randomly samples `10–15` turns in Pilot (`10–15%` in Phase 2) for independent blind re-scoring by the main Teacher, logging inter-rater agreement to `calibration_audit.jsonl` (target `>= 85–90%` on pass/fail and `premise_coverage` hard gate).

---

## 3. System Architecture & Autonomous Execution Flow

```mermaid
flowchart TD
    IN["data/interim/full_normalized_v7_translated.jsonl + images_v7/"] --> EXT["1. Extractor & Priority Classifier (pilot30 | tier_a | all, train-split safe)"]
    EXT --> SAN["2. BlindSessionSanitizer + Causal Prefix Compactor (1..t-1 + images)"]
    SAN --> FW{"3. Pre-Flight Blindness Firewall (assert_teacher_blind)"}
    FW -- "Leak Detected" --> BLK["Block & log to blindness_blocked.jsonl (0 tokens leaked)"]
    FW -- "Verified Blind" --> S1["4. Batch Stage 1 (PC GPU 0%, AIMD 4-24 slots): opencode-go/deepseek-v4.1-flash -> Direct stage1_reasoning + key_points[] + Lang Self-Review"]
    S1 --> EXP["4B. export-stage2-batch -> Redacted stage2_batch_input.jsonl + images manifest"]
    EXP --> S2["5. Batch Stage 2 (Colab A100 80GB): Qwen4 v4 (Base + v4 LoRA) -> Crisp On-Policy <think>"]
    S2 --> G1{"6. Stage 3A: Tier 1 Deterministic Gate (0 ms)"}
    G1 -- "Script Flagged" --> LR1["Context-Aware Language Self-Review (deepseek-v4.1-flash)"]
    LR1 --> G1
    G1 -- "Fail" --> RET["Retry Loop (max 3) + exact failure reason"]
    G1 -- "Pass" --> S3["7. Stage 3B: Multimodal Judge (deepseek-v4.1-flash 0-10) + Images"]
    S3 -- "Feedback Script Flagged" --> LR2["Self-Review Judge Feedback"]
    LR2 --> DEC
    S3 --> DEC{"Pass >= 7 & Hard Gates OK?"}
    DEC -- "No" --> DPO_R["Record DPO rejected + feedback"] --> RET
    RET --> S2
    RET -- "Exhausted (3/3)" --> FB["fallback_queue.jsonl (clean Stage 1 fallback)"]
    DEC -- "Yes (7-10)" --> ACC["accepted.jsonl -> Update Running Causal History for t+1"]
    ACC -- "Score 9-10 + had rejected" --> DPO_P["dpo_pairs.jsonl (chosen vs rejected)"]
    ACC -- "Random 10-15% Sample" --> CAL["Main Teacher Blind Spot-Check -> calibration_audit.jsonl"]
    ACC --> APP["8. apply -> full_normalized_v8_guided.jsonl -> 03_filter_rebalance.py -> processed_r2g_v5"]
```

---

## 4. Scope, Data Contracts & Storage Layout

### 4.1 Target Scope & Turn Key
- **Included sessions:** `claude-opus-5-6` and `claude-fable-5-2` only (`3,434` unique turns across `290` `v4` sessions; `385` sessions total in `full_normalized_v7_translated.jsonl`).
- **Excluded (untouched):** `claude-opus-5-5`, `claude-sonnet-5-5`, and Gemini `off` prose.
- **Unique Turn Key:** `turn_key = f"{session_id}::m{msg_index}::{sha256(original_thinking)[:12]}"` — supports all `77` tool-free turns where `tool_call_id` does not exist.
- **Priority Tiers:**
  - `pilot30`: `30` stratified `train`-only turns (`8` routine EN/TH, `8` recovery, `7` multimodal visual, `7` heavy planning / `Still writing`).
  - `tier_a`: High-ROI turns (`large-write` turns with write payload `>= 4,000` chars, OR `>= 5` consecutive same-prefix narrator paragraphs, OR `>= 3` `Still <verb>ing` status lines).
  - `all`: All eligible `Opus 5.6` + `Fable 5.2` turns ordered causally (`t = 1..k`) per session.

### 4.2 Resumable Output Directory (`data/interim/guided_thinking_v5/`)
Every artifact is append-only JSONL (atomic line flush) so interrupted runs resume cleanly from the last completed turn with zero wasted API spend:

| File | Contents |
|---|---|
| `queue.jsonl` | Extracted work items (`turn_key`, `session_id`, `msg_index`, `tier`, `bucket`, `source_lang`, `has_images`) |
| `blindness_blocked.jsonl` | Any turn blocked by Pre-Flight Blindness Firewall + matched pattern |
| `stage1.jsonl` | Blind Teacher outputs (`turn_key`, `reasoning`, `key_points[]`, `provider`, `latency_ms`) |
| `stage2_attempts.jsonl` | Every Base attempt (`turn_key`, `attempt`, `base_think`, `tier1_ok`, `tier1_reasons`, `lang_review`, `judge`) |
| `accepted.jsonl` | Final accepted rewrites (`turn_key`, `final_think`, `score`, `sft_weight`, `attempts_used`, `source`) |
| `dpo_pairs.jsonl` | On-policy `(chosen 9–10, rejected <7)` pairs with causal history reference & judge breakdown |
| `fallback_queue.jsonl` | Turns exhausting `max_retries=3` (carries clean `stage1_reasoning` fallback option) |
| `calibration_audit.jsonl` | Main Teacher spot-check re-scores vs `deepseek-v4.1-flash` scores + agreement flags |
| `summary.json` | Live aggregate metrics (`pass@1`, `pass@3`, score histogram, gate failures, calibration agreement, DPO count) |

---

## 5. CLI & Autonomous Operations Interface

Entrypoint: `scripts/06_guided_thinking_rewrite.py`

1. **Extract queue:**
   ```bash
   python scripts/06_guided_thinking_rewrite.py extract \
     --input data/interim/full_normalized_v7_translated.jsonl \
     --v4-dir data/processed_r2g_v4 \
     --images-dir data/interim/images_v7 \
     --scope pilot30 \
     --out-dir data/interim/guided_thinking_v5/pilot30
   ```
2. **Pre-flight Blindness Audit (0 API calls — mandatory before running Stage 1):**
   ```bash
   python scripts/06_guided_thinking_rewrite.py verify-blindness \
     --input data/interim/full_normalized_v7_translated.jsonl \
     --queue data/interim/guided_thinking_v5/pilot30/queue.jsonl
   ```
3. **Autonomous Execution (resumable, pluggable providers — e.g. `opencode-go/deepseek-v4.1-flash` + local `strata.exe`):**
   ```bash
   python scripts/06_guided_thinking_rewrite.py run \
     --input data/interim/full_normalized_v7_translated.jsonl \
     --images-dir data/interim/images_v7 \
     --out-dir data/interim/guided_thinking_v5/pilot30 \
     --mode standard \
     --teacher-backend opencode-cli --teacher-model opencode-go/deepseek-v4.1-flash \
     --base-backend openai-compat --base-url http://127.0.0.1:8091/v1 --base-model local --base-api-key-file KEY \
     --judge-backend opencode-cli --judge-model opencode-go/deepseek-v4.1-flash \
     --calibration-rate 0.15
   ```
   *(Also supports `--teacher-backend claude-cli|openai-compat|anthropic-api|mock`, `--base-backend opencode-cli|mock`, `--judge-backend openai-compat|mock` for offline dry-runs and CI tests. Note: `opencode-cli` overrides `OPENCODE_CONFIG_CONTENT={"mcp":{},"plugin":[],"permission":"deny"}` to eliminate ~79k-token MCP schema overhead and lock out all tools.)*
4. **Live Status & Calibration Report:**
   ```bash
   python scripts/06_guided_thinking_rewrite.py status --out-dir data/interim/guided_thinking_v5/pilot30
   ```
5. **Apply Accepted Rewrites to Normalized Sessions (before `03_filter_rebalance.py`):**
   ```bash
   python scripts/06_guided_thinking_rewrite.py apply \
     --input data/interim/full_normalized_v7_translated.jsonl \
     --accepted data/interim/guided_thinking_v5/pilot30/accepted.jsonl \
     --output data/interim/full_normalized_v8_guided.jsonl
   ```

---

## 6. Success Criteria & Go/No-Go Gates

| Gate | Requirement | Verification |
|---|---|---|
| **Blindness Guarantee** | `0` forbidden identity/meta leaks across `100%` of extracted Stage 1 payloads | `verify-blindness` passes with `blocked == 0` on real `full_normalized_v7_translated.jsonl` |
| **Pilot Quality (`pilot30`)** | `pass@3 >= 85%`, `0` prompt/hindsight/unintentional-language leaks, `0` copy-paste (`jaccard >= 0.85`), `0` fenced code blocks | Automated `status` report + manual 30-turn side-by-side inspection |
| **Judge Calibration** | Main Teacher spot-check agreement **`>= 85–90%`** on Pass/Fail and `premise_coverage == 3` hard gate | `calibration_audit.jsonl` summary |
| **Language Self-Review Accuracy** | Intentional themed foreign scripts (e.g., Japanese landing page) preserved; accidental CJK/VN leaks revised out | Unit tests + Pilot audit |
| **Lossless Apply & Downstream Compatibility** | Non-thinking messages byte-for-byte unchanged; `python -m train.check_dataset` passes at `32,768` tokens after `03_filter_rebalance.py` | Unit tests + Phase 3 check |
| **Dual Validation Loss Observability (`train/run_lora.py`)** | Keep existing `val_loss` (`<think>` masked, apples-to-apples vs `v4`) **AND** log `val_loss_thinking_raw` + `val_loss_thinking_guided` + `val_loss_by_slice` + `val_loss_multimodal` + `train_loss_thinking`/`train_loss_action` (full 12-item telemetry spec in Plan §9) | `train/run_lora.py`, `eval/harness_eval.py`, `eval/judge.py` + unit tests before Phase 4 |
