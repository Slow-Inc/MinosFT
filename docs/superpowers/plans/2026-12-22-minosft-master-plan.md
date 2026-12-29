# MinosFT Master Execution Plan

- **Date:** 2026-12-22
- **Status:** ARCHIVED (2026-12-26). Kept as the plan of 2026-12-22. Its teachers (Codex, OpenCode), data mix, token cap, local dual-GPU training budget, LoRA settings, 5-axis evaluation and issue numbers were all replaced since; the current state is in `docs/OPEN-WORK-LEDGER.md`, README §6 and the amendments of ADR 0001. Adaptive Tier calibration rows below are historical; current policy is [Adaptive Thinking Tier Policy](../../research/adaptive-thinking-tier-policy.md) (2026-12-29).
- **Architecture Decision:** [ADR 0001](../../adr/0001-teacher-selection-and-adaptive-reasoning.md)
- **Audit Baseline:** [`docs/audit_report.md`](../../audit_report.md) (`1,409` files, `4,493.84 MB`, `100,676` raw allowed lines, `76,584` tool calls, `314` recovery sessions)
- **Policy Config:** [`configs/filter_rules.yaml`](../../../configs/filter_rules.yaml)

---

## Verified Environment & Hardware Constraints

All planning numbers below are grounded in read-only host reconnaissance:

| Component | Verified Spec | Operational Impact |
| :--- | :--- | :--- |
| **GPU 0** | RTX 4070 Super — `12,282 MiB` VRAM (`11,434 MiB` currently used by desktop + `strata.exe`) | Stop `strata.exe` before training; leave desktop headroom (~`1–1.5 GiB`) |
| **GPU 1** | RTX 5060 Ti — `16,311 MiB` VRAM (`15,142 MiB` currently used by `strata.exe` + `strata-vision.exe` + Broadcast) | Stop `strata.exe`, `strata-vision.exe`, and Broadcast before training |
| **Combined VRAM** | `28,593 MiB` (~`27.9 GiB` dual-GPU total, heterogeneous Ada/Blackwell) | Heterogeneous VRAM (`12 GB` + `16 GB`) requires explicit `max_memory` / `device_map` split and 4-bit QLoRA |
| **System RAM** | `51,208,699,904` bytes (`47.7 GiB` / `48 GB` DDR5) | Sufficient for CPU-offloaded optimizer states or shard loading during quantization |
| **Disk Free** | `C:` **`21.19 GB`** / `930.35 GB` · `D:` **`1.53 GB`** / `476.94 GB` | **Hard blocker for Phase B:** must free **`60–80 GB`** before downloading HF `Qwen4-35B-A3B` safetensors, or train remotely |
| **Model Weights** | `Qwen4-35B-A3B` is **GGUF-only** locally (`47.18 GB` total incl. shard 2 PLE, `mmproj-BF16.gguf` `0.84 GB`, MTP shards) | Cannot QLoRA-train directly on GGUF; need HF safetensors download (or remote GPU cache) |
| **Training Venv** | `unsloth_studio` Python `3.12.10` (`torch 2.10.0+cu130`, `transformers 5.5.0`, `peft 0.18.1`, `trl 0.23.1`, `accelerate 1.14.0`, `bitsandbytes 0.50.2`, `unsloth 2026.8.22`, `datasets 4.3.0`, `safetensors 0.8.0`, `sentencepiece 0.2.2`) | Primary training runtime. **Note:** `deepspeed`, `vllm`, `llama_cpp`, `flash_attn`, `liger_kernel`, and `zstandard` are **not** installed in `unsloth_studio` |
| **Data-Prep Python** | System Python `3.11.9` (`torch 2.14.0+cpu`, `transformers 5.14.1`, `zstandard 0.25.0`) | Run `scripts/01`–`03` here (streaming CPU + `.zst` decompression), keeping GPU venv clean |

> **Pre-flight Gate 0 (Storage & GPU Release):** Before starting Phase B, (1) reclaim **`60–80 GB`** disk space (note: local GGUF/NVFP4 model storage holds `~90.6 GB` — archive unused packs or provision an external/remote disk) or switch Phase B execution to a rented cloud GPU, and (2) shut down `strata.exe`, `strata-vision.exe`, and Broadcast so ~`26.5 GiB` VRAM is free across both GPUs.

---

## Phase A — Data Collection & Curation (`01` → `02` → `03`)

### A.1 Verified Source Inventory & Action Plan

| Source | Audit / Recon Volume | Role in MinosFT | Critical Processing Rule |
| :--- | :--- | :--- | :--- |
| **`antigravity`** | `29` allowed Gemini 4 sessions (`2,998–3,015` turns; `988` parallel tool calls [`33.0%`]; `438` turns w/ think `> 600c`; `2,824` Thai-prompt turns; **`948` Thai outputs**) | **Primary teacher** & **sole approved source for natural Thai prose**, Tier 3 progressive reasoning, and parallel tool batching | Apply `model_weights` (`Neon 1.5 > Helium 1.0 > Hydrogen 0.6`). Keep `2,366` `<unknown>` turns (`2026-07-01`–`2026-11-13`) **excluded**. Drop `4` CJK-leaking output turns |
| **`claude`** | `646` files; **`52,557` deduped assistant turns** (`51,158` unique `tool_use`; `3,516` parallel [`6.69%`]; `302` recovery sessions; `12,590` Thai-prompt turns; **`5,348` Thai outputs**; `0` think `> 600c`) | **Primary teacher** for Error Recovery, iterative editing, and **English technical / tool-call execution** | **Must deduplicate streaming lines by `message.id`.** Apply `project_rebalance_weights` (`mip-research`/`Dynamic-KVCache` `0.45`; `OrionFX`/`Lynos` `1.4`; `Agentic-Management` `1.5`; `xeno-skills` `1.6`). **Drop all `5,348` Thai assistant prose outputs** (translationese). Drop `181` base64, `187` compact markers, and `7` CJK-tainted turns |
| **`codex`** | `685` files (`518` allowed sessions; `21,263` tool calls; `14` parallel bursts; `101` Thai-prompt sessions; **`2,912` Thai outputs**) | **Secondary teacher** for **CLI/exec tool calls & English technical summaries** | Truncate `2,255` `tool_result > 20k` chars (`8k` head / `8k` tail + error lines). **Drop all `2,912` Thai assistant prose outputs** (translationese). Drop `8` CJK-leaking outputs |
| **`opencode`** | `1` DB (`161` allowed `gpt-5.6-sol`/`luna` turns; `267` tool calls; `3` recovery sessions) | **Supplemental teacher** for GPT-5.6 **tool calls & English technical turns** | Read legacy `message`/`part` tables with `?mode=ro` only. **Drop any Thai assistant prose outputs.** Skip `session_v2` (`0` new allowed teacher turns; `2` exclusive sessions are `deepseek-v4.1-flash`) |
| **`.dsh/sessions`** | `231` `.zstd` files (`153.56 MB`; `0` allowed teachers) | **Stage 2 rejected pool** + **Eval task templates** | Extract `Qwen4-35B-A3B` loops (`42` loops, avg `5,712c`, `9` CJK leaks), plus `deepseek-v4.1-flash` (`295` loops, `190` CJK leaks) & `Qwen3.8` (`94` loops, `51` CJK leaks) as rejected traces only. **Never include in SFT** |
| **`gemini_cli`** | `5,102` `a2a-serv` metadata files (`0` chat sessions) | Disabled (`enabled: false`) | Never ingest |
| **Local trace files (`h3_traces`, `heldout_traces`)** | `s1k_records.json` (`1,000` `Gemini-thinking` + `123` `DeepSeek-R1`), `qwen3_records.json` (`303`), `otsci`/`omr`/`openr1` (`DeepSeek-R1`) | **Not usable as-is for SFT** | Permanently exclude all `DeepSeek-R1` records. Do **not** mix `s1k_records.json` `Gemini-thinking` unless Gemini version is verified `>= 4` |
| **Cached HF Eval Suites** | `MathArena` (`aime_2025`, `aime_2026`, `cmimc_2025`, `hmmt_feb_2025`), `AIME_1983_2024`, `olympiadbench`, `RULER-65536/131072-Qwen-3` | **Held-out eval** (+ prompt source for verified Pure Reasoning Anchor generation) | Keep test splits strictly held out from training |

### A.2 Stage 1 SFT — 5-Part Balanced Data Mix & Token Budget

Target dataset size for Stage 1 conservative LoRA SFT: **~`8M–12M` tokens** (~`3,500–5,500` clean multi-turn examples, capped at `max_seq_len = 8,192` tokens for local QLoRA feasibility; long Tier 3 trajectories packed carefully or up to `12,288` if benchmark passes).

| Slice | Share | Target Examples | Target Tokens | Primary Sources | Acceptance Criteria |
| :--- | ---: | ---: | ---: | :--- | :--- |
| **1. Tool-first & Parallel Batching** | **`40%`** | `1,600–2,200` | `3.2M–4.8M` | `antigravity` (`988` parallel turns, weight `2.0`), `claude` (`3,516` parallel turns + clean single-tool sequences, weight `1.5`), `codex`, `opencode` | At least `35%` of slice contains multi-tool parallel turns (`len(tool_calls) >= 2`); Tier 2 `<think>` `0–600c`; `0` redundant consecutive calls; `0` CJK leakage |
| **2. Error Recovery** | **`20%`** | `700–1,000` | `1.8M–2.6M` | `claude` (`302` recovery sessions), `codex` (`5`), `antigravity` (`4`), `opencode` (`3`) + backfill from allowed tool-error turns | Contains real `is_error` / non-zero exit → observation → fix → verification success; error lines preserved during `20k` truncation |
| **3. Complex Progressive Planning** | **`15%`** | `450–700` | `1.6M–2.5M` | `antigravity` (`438` turns w/ think `> 600c`, `Neon 1.5 > Helium 1.0 > Hydrogen 0.6`), curated `claude` multi-step plans | `max_thinking_chars: null`; passes `self_check_markers_per_1k <= 2.5` and `unique_4gram_ratio >= 0.55`; zero loops |
| **4. Trivial-Prompt Calibration** | **`10%`** | `500–800` | `0.2M–0.4M` | **Thai replies strictly from `antigravity` (Gemini 4 `Neon > Helium > Hydrogen`)** + English short Q&A from `antigravity`/`claude`/`codex` + curated Gemini 4 Thai greetings (`"สวัสดี"`, `"สรุปสั้นๆ"`, `"ok"`) | `<think>` is empty or **`< 50` chars**; zero tool calls; Thai prose only from `antigravity`; `0` CJK |
| **5. Pure Reasoning Anchor** | **`15%`** | `600–900` | `1.2M–1.7M` | Non-tool reasoning/math/code traces verified correct **strictly from allowed teachers** (Gemini 4 / Claude Opus-Sonnet / GPT-5.6/6) or non-looping verified-correct `Qwen4-35B-A3B` self-generations on non-held-out prompts | Zero tool calls; verified ground-truth answer; `0` loops; `0` CJK leakage; **no overlap** with held-out `MathArena`/`AIME_2025–2026`/`olympiadbench` eval splits |
| **Total** | **`100%`** | **`3,850–5,400`** | **`8.0M–12.0M`** | 4 allowed teacher sources + curated calibration/anchor | `90%` train / `10%` val split **strictly at session/task level** (never mid-session) |

### A.3 Normalization, Redaction & CJK Filter (`scripts/02_redact_normalize.py` → `03_filter_rebalance.py`)

1. **`scripts/02_redact_normalize.py`** (runs on system Python `3.11.9` with `zstandard 0.25.0`):
   - Stream-read all 4 enabled sources (`antigravity`, `claude`, `codex`, `opencode` via `?mode=ro`).
   - **Claude deduplication:** group streaming JSONL assistant events by `message.id` before assembling `<think>`, text, and parallel `tool_use` blocks.
   - **Drop noise:** `progress`, `file-history-snapshot`, `api-request-blob`, `api-request-shape`, base64 image payloads, and empty/corrupt turns.
   - **Secret & path redaction:** scrub API keys/tokens (OpenAI, Anthropic, Google, GitHub, HF, AWS, generic Bearer/env assignments), replace machine-specific home/drive paths with normalized placeholders (`/workspace/repo`, `/home/dev`).
   - **Thai Prose Source Policy (`language_policy`):** enforce `thai_prose_allowed_sources: [antigravity]` — drop assistant prose blocks containing Thai script (`\u0e00-\u0e7f`) from `claude` (`5,348` Thai outputs), `codex` (`2,912` Thai outputs), and `opencode`, while retaining their pure tool-call / code / English technical / error-recovery turns. Record dropped Thai prose counts per source in `data/interim/manifest.json`.
   - **CJK Leakage Filter:** regex detect `[\u3400-\u4dbf\u4e00-\u9fff]` inside assistant `<think>` and output text whenever the user prompt is Thai/English (non-CJK). Quarantine tainted turns and log exact counts in the dataset manifest.
   - **Qwen4 Chat Template Normalization:** map `system`, `user`, `assistant` (`<think>...</think>` + tool calls + text), and `tool` responses cleanly to `Qwen4-35B-A3B`'s exact Jinja chat template and tokenizer special tokens (verify against the downloaded HF `tokenizer_config.json` before full run).
   - **Manifest:** emit SHA-256 digest of `configs/filter_rules.yaml`, timestamp, per-source turn counts, dedup delta, redaction hit count, Thai-prose drop counts, and CJK drop count to `data/interim/manifest.json` (gitignored).
2. **`scripts/03_filter_rebalance.py`**:
   - Segment long `claude` / `antigravity` sessions at `compact` markers and user task boundaries.
   - Apply `head_tail_errors` truncation (`20,000` chars cap: `8,000` head + `8,000` tail + preserved error lines matching `error|exception|traceback|failed|exit code [1-9]`).
   - Run `analyze_thinking_quality()` and `count_redundant_tool_calls()`; exclude redundant loop turns and consecutive identical tool calls.
   - Enforce Thai Prose Source Policy at assembly time as a hard invariant (`0` Thai assistant prose turns from `claude`/`codex`/`opencode` in `train.jsonl` or `val.jsonl`; preserve `antigravity`'s `948` clean Gemini 4 Thai output turns as the Thai prose core).
   - Apply source weights (`antigravity` `2.0`, `claude` `1.5`, `codex` `1.0`, `opencode` `1.0`), Gemini 4 tier weights (`Neon 1.5 > Helium 1.0 > Hydrogen 0.6`), and Claude `project_rebalance_weights`.
   - Assemble the 5-part mix, split `90/10` at session/task level into `data/processed/train.jsonl` and `data/processed/val.jsonl`, plus `data/processed/dpo_rejected.jsonl` mined from `.dsh/sessions` (`Qwen4-35B-A3B` first, then `Qwen3.8` / `DeepSeek` loops & CJK leaks).
   - **Mandatory human spot-check:** inspect 20 random samples (4 per slice, incl. Thai parallel tool batch, `is_error` recovery, `"สวัสดี"` trivial turn, and pure reasoning anchor) for zero leaks, clean template rendering, and preserved `<think>`.

---

## Phase B — Hardware-Aware LoRA/QLoRA Training (`train/run_lora.py`)

### B.1 Local Memory Budget (`Qwen4-35B-A3B` MoE on `12 GB` + `16 GB` VRAM + `48 GB` DDR5)

`Qwen4-35B-A3B` has ~`35B` total parameters (`~3B` active per token). Even with 4-bit NF4 quantization (`bitsandbytes 0.50.2`), **all 35B weights must be resident or offloaded** (`~19–22 GB` quantized weights + router/embeddings/lm_head in BF16):

| Memory Component | Estimated Footprint | Placement Strategy |
| :--- | ---: | :--- |
| 4-bit NF4 Base Weights (`35B` MoE) | ~`19.5–21.5 GiB` | Split across GPU 0 (`max_memory[0] = "9.5GiB"`) + GPU 1 (`max_memory[1] = "13.5GiB"`) |
| LoRA Adapter + Gradients (BF16/FP32, `r=16`) | ~`0.6–1.2 GiB` | Resident on same GPUs as targeted layers |
| 8-bit Paged AdamW Optimizer States | ~`0.5–1.0 GiB` | `paged_adamw_8bit` (spills cleanly to `48 GB` DDR5 on spikes) |
| Activations (`bs=1`, `seq_len=4096–8192`, grad ckpt) | ~`2.0–4.0 GiB` | `gradient_checkpointing_enable(use_reentrant=False)` + `torch.bfloat16` |
| **Total Peak VRAM** | **`~23.0–27.0 GiB`** | Tight fit inside `27.9 GiB` combined VRAM; **requires stopping `strata.exe` and running Phase B benchmark first** |

*Fallback if `4096`+ OOMs on heterogeneous `12+16 GB` split:*
1. Cap `max_seq_len` at `4096` (or `6144` with `device_map` shifting embeddings/head/first layers onto GPU 1 `16 GB` and fewer decoder blocks on GPU 0 `12 GB`).
2. Offload MoE inactive expert projections or optimizer states (`llm_int8_enable_fp32_cpu_offload=True` / CPU offload via `accelerate`) into `47.7 GiB` DDR5 — slower step time, guaranteed no OOM.
3. If disk space (`C: 21.19 GB`, `D: 1.53 GB`) is not cleared locally, run the identical `train/run_lora.py` + `configs/lora_qwen4_35b_a3b.yaml` on a single rented `48 GB` / `80 GB` cloud GPU (L40S / A100 / H100), download only the small LoRA adapter (`~200–400 MB`), and merge/quantize back to GGUF for local `Strata` inference.

### B.2 Stage 1 Conservative QLoRA Hyperparameters (`configs/lora_qwen4_35b_a3b.yaml`)

Designed specifically to **prevent reasoning regression** on a 35B MoE base model:

| Hyperparameter | Starting Value | Rationale |
| :--- | :--- | :--- |
| **Quantization** | 4-bit NF4 (`bnb_4bit_use_double_quant=True`, `compute_dtype=bfloat16`) | Fits `35B` total weights inside `27.9 GiB` dual-GPU VRAM |
| **LoRA Rank / Alpha / Dropout** | `r = 16`, `lora_alpha = 32`, `lora_dropout = 0.05` | Conservative capacity prevents overwriting core knowledge (sweep `r=8` vs `r=32` only if underfit) |
| **Target Modules** | Attention (`q_proj, k_proj, v_proj, o_proj`) + shared/router-safe MLP (`gate_proj, up_proj, down_proj`); **verify MoE module names in `Qwen4-35B-A3B` first** (do NOT blindly corrupt `router`/gate weights — test attention-only vs attention+MLP) | MoE routing instability causes severe regression if router logits shift aggressively |
| **Learning Rate & Schedule** | `1e-4` peak (`5e-5` fallback if regression), cosine decay, `warmup_ratio = 0.05` | Gentle behavioral shift preserving base calibration |
| **Batch Size** | `per_device_train_batch_size = 1`, `gradient_accumulation_steps = 16` (effective `16`) | Keeps activation memory minimal on `12+16 GB` split |
| **Sequence Length & Packing** | `max_seq_len = 8192` (fallback `4096`), **no cross-session packing** (or masked attention if supported) | Keeps `<think>` + tool outputs intact without cross-task bleed |
| **Loss Masking** | **Assistant-only completion loss** (`labels = -100` on `system`, `user`, and `tool_result` tokens) | Prevents wasting capacity memorizing giant CLI logs and keeps tool schema sharp |
| **Epochs** | `1.5–2` epochs with eval checkpoint every `0.25` epoch | Stop early if validation Pure Reasoning Anchor loss starts rising |
| **Optimizer & Precision** | `paged_adamw_8bit`, `bf16 = True`, `gradient_checkpointing = True` | Verified supported by `bitsandbytes 0.50.2` + `torch 2.10.0+cu130` (RTX 40/50 native BF16) |
| **Attention Implementation** | `sdpa` (PyTorch built-in) | `flash_attn` and `liger_kernel` are not installed in `unsloth_studio` |

*Note on `unsloth`:* `unsloth 2026.8.22` is installed in `unsloth_studio`; run a 10-step smoke test comparing Unsloth single-GPU/dual-GPU compatibility against standard `transformers` + `peft` + `trl` `SFTTrainer` (multi-GPU `device_map` is often more predictable with plain `transformers`/`peft`/`accelerate` on heterogeneous `12+16 GB` GPUs).

### B.3 Optional Stage 2 — On-Policy DPO / ORPO (`trl 0.23.1`)

Triggered **only** if Phase C evaluation after Stage 1 shows:
- `cjk_leakage_rate > 0%`, OR
- Trivial-prompt `<think>` median `>= 50` chars, OR
- Residual self-check loop rate `> 2%` on `.dsh`-style prompts.

Configuration:
- Load Stage 1 LoRA checkpoint (merged or continued adapter with `DPOTrainer` / `ORPOTrainer` from `trl 0.23.1`).
- Dataset: `500–1,200` preference triples (`prompt`, `chosen`, `rejected`):
  - `chosen`: clean Gemini 4 / Claude / Codex turn (concise Tier 1/2 or loop-free Tier 3, `0` CJK).
  - `rejected`: real local failures from `.dsh/sessions` (priority 1: on-policy `Qwen4-35B-A3B` loops/CJK leaks; priority 2: `Qwen3.8-Flash-Next-Strata` / `qwen3.8-27b-fp8`; priority 3: `deepseek-v4.1-flash` CJK/loop traces).
- Hyperparameters: `beta = 0.1`, `lr = 5e-6` to `1e-5`, `1` epoch, `max_length = 4096`. Re-run full Phase C eval before promoting.

---

## Phase C — 5-Axis Evaluation Suite (`eval/harness_eval.py`)

Run **side-by-side** (Base `Qwen4-35B-A3B` vs Stage 1 LoRA vs optional Stage 2 DPO/ORPO) on the exact same frozen task set, temperature/sampling params, and harness tools (`DeepSeek Harness`, `OpenCode Browser`, `Strata-xeno`). Record unmeasured cells honestly as `not measured` (`DESIGN.md:25`).

| Axis | Concrete Metrics | Test Set / Harness | Pass / Ship Gate |
| :--- | :--- | :--- | :--- |
| **1. Tool-first & Parallel Batching** | `tool_first_rate`, `schema_validity_rate`, `parallel_batch_rate` (`turns w/ >=2 independent calls / eligible turns`), `redundant_tool_call_rate` | `30–40` real engineering tasks derived from `.dsh` project clusters (`Dynamic KVCache`, `xeno-skills`, `Strata`, `MangaDock`, `Agentic Framework`) | `tool_first_rate` **improves** over base; `schema_validity >= 98%`; `parallel_batch_rate` **improves**; `redundant_tool_call_rate` **decreases** |
| **2. Adaptive Reasoning (3-Tier)** | **Tier 1:** median/p95 `<think>` chars & tool-call count on trivial prompts (incl. `"สวัสดี"`, `"2+2=?"`, `"ขอบคุณ"`, `"ok"`). **Tier 2:** `<think>` chars on routine tool tasks. **Tier 3:** progressive depth & `loop_rate` (`>2.5/1k` markers or `4gram < 0.55`) on architecture tasks | `20` trivial bilingual TH/EN prompts + `25` routine tool tasks + `15` complex planning tasks | Tier 1: `<think>` empty or **`< 50` chars** (`0` tool calls) on `>= 95%` prompts; Tier 2: median `100–600` chars; Tier 3: **`loop_rate <= 2%`** (down from `16.2%` baseline in `.dsh`!) |
| **3. Error Recovery** | `recovery_rate` (fraction of injected/real `is_error` / exit code `!= 0` tasks resolved with passing verification), `mean_retries_to_pass` | `20` seeded broken-code / failing-test / missing-path tasks in sandboxed repos | `recovery_rate` **improves** over base without infinite retry loops |
| **4. Zero CJK Leakage** | `cjk_leakage_rate` (separate rates for `<think>` and final output via `[\u3400-\u4dbf\u4e00-\u9fff]`) | **All** Thai & English prompts across Axes 1–3 & 5 | **`0.0%`** output leakage and **`<= 0.1%`** thinking leakage (target `0.0%`) |
| **5. No Regression on Base Reasoning** | Accuracy delta (`Δ acc`) + spurious tool-call rate on non-tool prompts; long-context recall sanity check | Cached HF benchmarks: `MathArena` (`aime_2025`, `hmmt_feb_2025`), stratified subset of `olympiadbench`, plus `lighteval/RULER-65536-Qwen-3` | `Δ acc >= -2.0 pp` (no statistically significant drop) and spurious tool-call rate `0%` on pure reasoning prompts |

---

## Phase D — Ordered Execution Roadmap (Issues `#2` → `#6`)

| Issue | Scope & Deliverables | Depends On | Verification Gate |
| :--- | :--- | :--- | :--- |
| **`#2`** *(done, pending merge)* | `configs/filter_rules.yaml`, `scripts/01_audit_logs.py`, `tests/test_audit_logs.py`, `docs/audit_report.md`, `README.md`, ADR `0001`, Master Plan | — | `8/8` pytest passing; privacy scan clean (`0` leaked paths/secrets); merge to `main` |
| **`#3`** | `scripts/02_redact_normalize.py` + `tests/test_redact_normalize.py`: Claude `message.id` dedup, secret/path redaction, **Thai Prose Source Policy gate** (`antigravity` only), CJK-leakage filter, `Qwen4-35B-A3B` chat template normalization, `data/interim/manifest.json` | `#2` merged + HF `tokenizer_config.json` check | Unit tests (dedup, redaction, Thai-prose gate, CJK regex, template round-trip) + manual spot-check of `20` redacted samples |
| **`#4`** | `scripts/03_filter_rebalance.py` + `tests/test_filter_rebalance.py`: session segmentation, `20k` `head_tail_errors` truncation, progressive loop filter, Gemini 4 tier & Claude project rebalancing, 5-part Data Mix assembly (`train.jsonl` / `val.jsonl`), Pure Reasoning Anchor curation, `.dsh` `dpo_rejected.jsonl` miner | `#3` merged | Unit tests (no mid-session split leakage, exact mix tolerances, `0` excluded models, `0` non-`antigravity` Thai prose, `0` CJK in SFT) + manifest diff |
| **`#5`** | Storage/GPU pre-flight (`60–80 GB` freed or remote GPU provisioned; `strata.exe` stopped) + `configs/lora_qwen4_35b_a3b.yaml` + `train/run_lora.py` + 10-step dual-GPU QLoRA benchmark locking `max_seq_len`, `device_map`, MoE target modules, VRAM peak, and tokens/sec | `#4` + **Pre-flight Gate 0** | Measured peak VRAM `< 27.0 GiB` with 0 OOMs; throughput & ETA documented |
| **`#6`** | Stage 1 LoRA SFT run → Phase C `eval/harness_eval.py` (5-axis Base vs Stage 1 report) → **conditional** Stage 2 DPO/ORPO if `cjk_leakage_rate > 0%`, trivial think `>= 50c`, or loop rate `> 2%` → re-eval & GGUF export/quantize for local `Strata` | `#5` | Side-by-side 5-axis eval table passes all Phase C ship gates |

### Immediate Next Action After `#2` Merges

1. Free **`60–80 GB`** disk space (or decide on remote GPU execution) in parallel with filing bilingual GitHub issues `#3`–`#6` (updating `docs/OPEN-WORK-LEDGER.md` to clear 🔴 UNTRACKED rows).
2. Fix Claude `message.id` deduplication first inside `#3` (`scripts/02_redact_normalize.py`) and optionally backport a dedup metric to `scripts/01_audit_logs.py` so audit and normalization counts agree exactly (`52,557` vs `96,015`).
3. Verify `Qwen4-35B-A3B` exact chat template and MoE module names before locking `configs/lora_qwen4_35b_a3b.yaml`.
