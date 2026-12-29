# Qwen4-35B-A3B: Architecture, Failure Modes & Fine-Tuning Engineering Notes

> **Status:** Active Project Knowledge Reference (`MinosFT v5+`)
> **Date:** 2026-12-28
> **Model:** `Qwen/Qwen4-35B-A3B` (released 2026-12-04, Apache 2.0)
>
> **Corrections (2026-12-28):** see §6 and [the evidence check](2026-12-28-qwen4-efficient-behavior-evidence.md). In particular, `arXiv:2608.30320` is the Qwen3.8-Next design paper, not a Qwen4-35B paper, and the vLLM #72149 framing in §3.2 is broader than the issue actually says.

---

## 1. Architecture Summary

- **Backbone:** 40-layer `3:1` hybrid (`10 × [3 × Gated DeltaNet → MoE + 1 × Qwen Sparse Attention (QSA) → MoE]`).
- **MoE:** 35B backbone, 256 routed experts (`8 routed + 1 shared ≈ 3B active/token`), 4-branch Gated Residual connections.
- **Additional Modules:**
  - `~20B` Layer-2 N-gram Embedding (`PLE` / `Engram` table, `per_layer_token_embd.weight` in GGUF / `ngram_embedding` in HF) — kept off-VRAM in host RAM (`_no_placement_params`) or mmap.
  - `0.45B` 27-layer ViT with 3-axis `(T, H, W)` RoPE.
  - `~2B` Multi-Token Prediction (`mtp.*`) drafting head.
- **Total Stored Footprint:** `~56.8B` params (`113.7 GB` BF16 / `~36.2 GB` `UD-Q4_K_XL` / `~21.7 GiB` VRAM for 4-bit decoder layers with Engram in host RAM).
- **Native Context:** `1,048,576` tokens (`arXiv:2608.30320`).

---

## 2. Core Strengths & Architectural Causes

| Area | Empirical Evidence | Root Cause |
|---|---|---|
| **Agentic SWE & Workflow** | DeepSWE v1.1 `61.8`, NL2Repo `51.7`, AutomationBench `57.9`, Terminal-Bench 4.1 `21.2` (`#1 <128B`), HumanEval `94.51%` (attribution disputed; see [benchmark evidence note](2026-12-30-behavior-bottleneck-benchmark-evidence.md)) | 256 routed experts specialize cleanly for tool/code workflows; 4-branch Gated Residual stabilizes deep trajectories. |
| **Decode Speed & Tiny KV Cache** | `161–301 tok/s` (RTX 5090 4-bit `175 → 224 tok/s` with MTP); Thai `396 chars/s` (`~2.5 chars/tok`) | 75% layers are linear-state Gated DeltaNet (`O(N)`, zero KV growth); only 10/40 layers hold KV cache (`QSA`, tiny NVFP4/Q8_0 KV footprint). |
| **Visual Inspect / 3D / UI** | Structured table-to-JSON `5/5`, SVG layout checks `17/17`, strong browser-loop visual iteration | 27-layer ViT + 3-axis RoPE + iterative inspect-then-fix habit when given visual tools. |
| **Low Hallucination** | `79.6%` non-hallucination (AA v5.0.2); `5/5` on ambiguous/impossible Plotly Bench prompts | Conservative post-training calibration against guessing without evidence. |

---

## 3. Known Weaknesses & Root Causes

### 3.1 Single-Shot Factual Recall & Deep Single-Shot Coding Ceiling
- **Symptoms:** SimpleQA Verified `12.9%`, HLE-Diamond `11.1%`, FrontierCode-AA 2.0 `16.1`, SWE-rebench `29.7%`, BIM coding `61/100`.
- **Root Cause:** Only `~3B` active parameters per forward pass limits rare-fact recall and simultaneous multi-constraint holding. The base model compensates with verbose `<think>` (`278k` avg output tokens/task on Artificial Analysis vs `87.8k` peer median) and heavy tool calls.

### 3.2 Bipolar `<think>` Failure Modes: Doom Spiral vs. Empty `</think>` Skip
- **Doom Spiral:** In `high`/`xhigh` effort, long contexts (`>230k–500k`) or `tool_choice="required"` can trigger endless self-checking loops (`"hmm - hmm"`, `"I'll stop thinking now and do it"`) hitting `32k` without emitting a tool call (`vLLM #72149`).
- **Empty `</think>` Skip (`vLLM #72149`):** Because the chat template prefills `<think>`, skipping reasoning only requires sampling `</think>` on token 1. When prior turns contain empty `<think></think>` (`preserve_thinking=False` or mixed non-thinking turns), `P(</think>)` spikes from **`0.04%` → `33.1–59.4%`** (`high`) and **`50.5–89.9%`** (`low`), causing `40–51%` of turns to skip reasoning and loop tool calls.

### 3.3 Long-Horizon Spec / Constraint Drift
- **Symptoms:** Passes self-written tests while dropping an original requirement from early in the prompt; occasional short-string copy drift under FP8.
- **Root Cause:** No full-attention anchor layers — 75% Gated DeltaNet compresses history via decay gate `α_t` (lossy state), and 25% QSA caps attention at **512 blocks / 2,048 tokens per query** via the top-k indexer (`arXiv:2608.30320`). Any constraint missed by the indexer vanishes from attention.

### 3.4 Thai / Multilingual Hanzi & English Leakage
- **Symptoms:** On 4,060 TH/EN prompts (iApp OpenThai 2.2), Base leaks non-TH/EN scripts (mostly Hanzi) on `30.3%` (off/greedy), `41.2%` (off/sampling), and **`58.6%`** with thinking enabled; spurious mid-sentence English insertions reach `39.1–79.1%`.
- **Root Cause (Weight-Level Readout Breakdown):** Internal Thai representation stays intact (`0.9835` projection across all 40 layers), but fails at `lm_head` (`output.weight`) due to 5 compounding factors:
  1. **Vocab skew:** Out of `248,320` tokens, CN=`22.41%`, EN=`28.25%`, TH+digits+symbols=`5.93%` → multi-token Thai words lose to single-token Hanzi.
  2. **Low Thai `output.weight` row norm:** `0.42–0.64` across `~1,730` Thai tokens weakens logit dot-products.
  3. **Open-parenthesis `(` trap:** Immediately after `(`, Thai projection collapses **`-65.9%`** (`0.9835 → 0.3351`) due to bilingual parenthetical translation priors.
  4. **Post-`</think>` residual inertia:** 4 residual streams carry EN/CN inertia from `<think>` into visible Thai prose.
  5. **`presence_penalty` amplification:** High `presence_penalty` (e.g. `1.5`) penalizes repeated Thai function words (`ที่`, `ของ`, `การ`) while unseen Hanzi tokens suffer zero penalty (`llama.cpp #34036`).

### 3.5 Tool-Call Schema & Vision-Reasoning Disconnect
- **Schema & Booleans:** Without strict grammar, may emit Python `True`/`False` (BFCL multi-turn drops `156 → 125/200`); with strict closed grammar, wanting an extra field can loop `<tool_call>` until `max_tokens` (`basalt #1795`); placing closing code fences directly against `<tool_call>` breaks parsers (`gufo #1678`).
- **Vision-Reasoning Disconnect:** Occasionally describes an image accurately yet contradicts its own visual observation when concluding.

---

## 4. Critical Fine-Tuning, LoRA & Merge Traps (Dec 2026 Findings)

1. **BF16 ULP Merge Cliff (`HF #175`):**
   - Merging low-LR LoRAs (e.g., DPO/RL `r=16, lr=5e-6`) through BF16 destroys **`75.9%` (DPO) to `86.1%` (dense GRPO)** of `ΔW` because updates fall below `0.5 × BF16 ULP`.
   - **Mitigation:** Merge in **FP32 directly into GGUF/Q8** (as `train/merge_lora_gguf.py` already does with stochastic `round_q8`), or use `lora_merge_aware: bf16`. For any future DPO pass on `dpo_pairs.jsonl`, use `r=32 / alpha=64, lr=1.2e-5–1.5e-5` and NEVER merge via raw BF16.
2. **256-Expert BF16 Router Tie (`HF #169` / `transformers#52093`):**
   - Computing router `[T, 2048] @ [2048, 256]` in BF16 produces exact rank-8 vs rank-9 expert ties on **`32.29%`** of tokens (peaking at **`43.75%`** in Layer 39).
   - **Mitigation:** Ensure `mlp.gate` router projection runs in **`float32`** during training (`+0 MB` VRAM, cuts ties to `0%`).
3. **Joint Vision SFT Text Forgetting (`HF #175` / Apex):**
   - Mixing short/hollow visual caption or bare JSON vision samples into joint SFT drops MMLU-Pro by **`-14%`**.
   - **Mitigation:** Keep vision tower frozen (`finetune_vision_layers=False` in `train/run_lora.py`) and only include deep, grounded multimodal reasoning turns (never hollow short captions).
4. **Target Modules, 4-bit Scope & MTP Head Re-Alignment:**
   - Target all 10 QSA attention projections (`q_proj, k_proj, v_proj, o_proj`) + all 30 GDN projections (`in_proj_qkv, in_proj_z, out_proj`) — already verified in `train/chat_mask.py` (`ADAPTER_MODULES`).
   - Avoid quantizing attention, GDN, and shared experts on-the-fly (`load_in_4bit=True` across all linear layers nearly doubles KLD: `0.1467` vs `0.0777` when quantizing only routed experts). Verify `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` keeps attn/GDN/shared experts in higher precision and log actual dtypes in `report.json`.
   - Optional post-SFT step (`omp-lora`): re-align `mtp.*` head on the final `v5` checkpoint to recover speculative acceptance (`0.511 → 0.753`, **`+24.4%` free decode speedup**, `60/60` identical outputs).
5. **Inference Batching Caveat (`Unsloth QSA Indexer`):**
   - In `transformers 5.27.0` + Unsloth, `qwen4_topk_indexer_forward` disables query chunking whenever `cache is not None`, allocating `[B, S, H_idx, G]` in FP32 (`~41 GiB/slot` at `24k` ctx). Always chunk `q` along `seq_length` (e.g. `chunk=256`, implemented in `scripts/colab_stage2_batch.py`) or serve GGUF via `llama-server` with `--kv-unified --cache-ram 0 --cache-type-k q8_0 --cache-type-v q8_0`.

---

## 5. MinosFT `v5` Enforcement Checklist (Dataset & Training)

| Failure Mode | `MinosFT v5` Concrete Mitigation | Status |
|---|---|---|
| **Off-policy `<think>` degradation (`-8 pts` SWE)** | Stage 2 on-policy rewrite (`Qwen4 v4`) + `verbatim_copy` Tier-1 rejection + Stage 3B cross-family Judge (`opencode-go/muse-ember-1.1`) | Active in `v5` |
| **`<think>` drowning short `<tool_call>` gradients** | SAD segment weighting (`[REASON]` vs `[ACT]`, `arXiv:2505.13820`) + separate `eval_thinking_loss` telemetry in `train/run_lora.py` & `train/chat_mask.py` | Planned before `v5` run |
| **Empty `</think>` skip cascade (`vLLM #72149`)** | Zero empty `<think></think>` turns mid-session (`v5.1` whole-session backfill + preserve cleaned original thinking on any unaccepted retry turns); keep `off_share` isolated to short/language turns | Active in `v5` |
| **QSA/DeltaNet long-horizon spec drift** | Anchor key constraints briefly inside mid/late-session `<think>` to pull them back into QSA's `2,048`-token budget | Active in `v5` + `v5.1` |
| **Thai Hanzi leak & `(` parenthesis trap** | Context-aware script detector + auto-revision across Stage 1 & Stage 2 (`0` residual leaks); pure-Thai `<think>` on Thai turns; verify Thai + `(` + EN tech anchor coverage in `processed_r2g_v5` | Active in `v5` |
| **Teacher `bash` habit leakage & schema bugs** | `v5.1` structured-`Edit` filter (`bash_ratio <= 70%`, `bash_hacks < Edit/Write`); pre-train audit of `bash`/`Edit` ratio, lowercase JSON `true/false`, and no closing fence touching `<tool_call>` | Active + pre-train audit |
| **BF16 router ties & ULP merge cliff** | Verify/patch FP32 `mlp.gate` router projection in `train/run_lora.py`; keep FP32→Q8 stochastic merge (`train/merge_lora_gguf.py`); apply DPO LR/rank guard if running follow-up DPO on `dpo_pairs.jsonl` | Planned before `v5` run |

## 6. Corrections from the 2026-12-28 evidence check

> Full quotes, URLs and claim-by-claim verdicts: [2026-12-28-qwen4-efficient-behavior-evidence.md](2026-12-28-qwen4-efficient-behavior-evidence.md). Checked via opencode `websearch` + primary pages/APIs on 2026-12-28.

- **Architecture sources:** `arXiv:2608.30320` ("On the Design of Qwen3.8-Next Architecture…") is about `Qwen3.8-Flash-Next` 125B/6B with a 51B n-gram table; it is not a Qwen4-35B paper. Qwen4-35B facts here rest on the model card, `config.json`, and safetensors header counts. `~2B MTP` counts the borrowed embedding + output head; standalone `mtp.*` is ~0.86B (1 layer). Total stored is 56,823,261,843 parameters; "3B active" vs "~3.8B active" is definitional (layers 2.81B; 3.83B including both vocab matrices).
- **vLLM #72149:** the empty-block/skip mechanism is real, but "doom spiral", "hmm - hmm" and "I'll stop thinking now and do it" are not in the issue (community observations/shorthand); `tool_choice="required"` appears only in a llama.cpp comment (9/10 Q8_0, 10/10 IQ3_XXS reached the 32,768-token cap with no call). Verified: single-turn first-token P(`</think>`) low 23.0%, high 0.04%, xhigh 0.00%; at the next tool-loop step, empty prior blocks changed skip rates low n=1 36.0→89.9%, low n=3 76.8→50.5%, high n=1 29.6→59.4%, high n=3 16.9→33.1% (raised in 6 of 8 comparisons). `40–51%` zero-reasoning turns come from cross-engine agent runs/Kilo low; high + `preserve_thinking=true` stayed much lower (12% steps, longest zero run 2). `preserve_thinking` defaults true; false drops reasoning before the last user turn.
- **Spec drift mechanism:** the Gated DeltaNet decay + QSA 2,048-token-budget explanation is a hypothesis; the architecture facts are verified, but no fetched source causally tests indexer misses against constraint drops.
- **Thai/foreign-script attributions:** 30.3/41.2/58.6% foreign-script answers and 39.1/57.1/79.1% English insertion are iApp/OpenThai. Patronus is Japanese (Chinese 58.3→5.0%, English 68.7→9.2%). The `(` projection drop (0.9835→0.3351) and row-norm 0.42–0.64 for ~1,730 Thai tokens come from a secondary summary of a Centillex report (primary not retrieved; single-secondary-source). llama.cpp #34036 is a 15-language test showing `presence_penalty=1.5` worsens leaks. OpenThai 2.2.1 also shows a trade-off: 27/200 Chinese-prompt loops (original 0) and whole-answer non-Chinese compliance 20/23→6/23.
- **Merge / vision:** the merge cliff is two stacked effects (NF4 QLoRA quant→dequant + BF16 ULP rounding); 86.1% is 310 dense linears. Joint Vision SFT −14% MMLU-Pro is verified; the "short/hollow captions" cause is not in HF #175; split-tower merging recovered it and the same post reports loops 19→22.
- **Benchmarks:** HumanEval 94.51 is not an official Qwen card number (155/164; provenance ambiguous). Other benchmarks mix Qwen chart, Artificial Analysis, Epoch/trackers and moving versions; see the evidence note for date/version provenance.
