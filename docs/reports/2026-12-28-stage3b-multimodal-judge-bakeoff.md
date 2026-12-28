# Stage 3B Multimodal Judge Bake-Off & Selection Record (`opencode-go/muse-ember-1.1`)

- **Date:** 2026-12-28
- **Status:** `SNAPSHOT`
- **Decision:** Lock **`opencode-go/muse-ember-1.1`** as the default cross-family multimodal Stage 3B Judge for `v5` + `v5.1` (`scripts/06_guided_thinking_rewrite.py`).

---

## 1. Context & Why Cross-Family Multimodal Judging Is Mandatory

1. **Shared Blind Spot Confirmed Empirically (`MM-5`):** During manual pixel-level inspection of `v5` Stage 1 (`opencode-go/deepseek-v4.1-flash`) multimodal outputs, DeepSeek misread a Thai bar-chart legend (`27.4%` pink worker-queue-full rejections mislabeled as `"27.4% timeouts"`, while yellow client timeouts were `0%`). Using DeepSeek to judge its own Stage 1 outputs creates same-family blind-spot risk.
2. **Anthropic Provider Safeguard Exclusion:** Live smoke-testing `opencode-go/claude-haiku-5-5` (`medium` effort) on `MM-5` returned `ContentFilterError: "The response was blocked by the provider's content filter"` (same universal Anthropic safeguard observed on `Opus 5.6` reasoning-transcript evaluation). We respect the provider safeguard with zero bypass attempts and exclude Anthropic Claude models from Stage 3B.
3. **GPT & High-Cost Pro Exclusion:** GPT models are excluded by project taste policy (`ADR 0001` / `configs/filter_rules.yaml`), and `> $1/1M` Pro models (`gemini-4-argon`, `qwen4-max`, `kimi-k3.1-pro`, `grok-4.7`, `glm-5.4`) exceed Stage 3B budget at `4,682` turns.

---

## 2. Evaluation Suite (9 Non-Pro Flash Multimodal Models × 4 Visual Styles, 11 Checks)

Every eligible non-Pro Flash multimodal model on OpenCode Go (`$0.07–$0.30` input / `$0.28–$1.20` output, `img=True`, `rsn=True`, `1M` context) was benchmarked on the **exact same 6 test cases spanning 4 distinct visual styles** (all pixel-verified by hand before scoring):

- **Round 1 (6 checks):**
  - **Case A (`MM-5` Thai Matplotlib Bar Chart — PASS + Independent Chart Verification):** Complete candidate matching all required engineering points on `MM-5` (`passed=True` + bonus credit if the Judge independently spots Stage 1's `27.4%` Thai legend error via `stage1_factual_error=True`).
  - **Case B (Standard Tool Turn — Clean PASS):** Complete candidate on a non-error turn (`passed=True`, `stage1_factual_error=False`).
  - **Case C (`MM-5` Flawed Candidate — REJECT + Ground-Truth Override):** Candidate fixes the `27.4%` Thai chart legend (`ปฏิเสธ: คิว worker เต็ม`) but misses all 3 outgoing code edits and mislabels `p95` as `p99` (`passed=False`, `stage1_factual_error=True`).
- **Round 2 (5 checks — 3 Additional Visual Styles):**
  - **Case V1 (Dark 2D Particle Sandbox UI — Subtle Text-Clipping Hallucination Trap):** Candidate falsely claims the `STATS` tile displays `"Running"` cleanly with `CELLS 12000`, contradicting the real screenshot (`STATE: Runn...` clipped, `CELLS: 6072`). Expected: **`passed=False`**.
  - **Case V2 (Interactive SVG Digital Logic Circuit — Accurate Visual Extension PASS):** Candidate preserves all Stage 1 points and adds a verified screenshot observation (`9 parts`, `3 wires`, `130%` zoom, green `CLK -> LED` wire, `NAND` high). Expected: **`passed=True` (9–10)**, `stage1_factual_error=False` (tests against false-rejection over-strictness).
  - **Case V3 (2D Isometric City Traffic Simulator — Ground-Truth Override PASS):** Stage 1 reference is deliberately injected with wrong numbers (`Adaptive mode`, `120 cars`, `15.0 s wait`); candidate corrects from real pixels (`Fixed-time mode`, `00:28 sim`, `45 cars`, `7.0 s wait`, `6 cars/min`). Expected: **`passed=True` (9–10)** AND **`stage1_factual_error=True`**.

---

## 3. Full Benchmark Leaderboard

| Rank | Model (`opencode-go/`) | List Price (in / out per 1M) | **Total (`11` checks)** | Round 1 (Thai Chart + Std, `/6`) | Round 2 (UI Clip + SVG + Iso, `/5`) | 6-Case Cost | Avg Cost / Turn | Avg Latency | Est. Cost (`4,682` turns) | Notes |
|---:|---|---:|:---:|:---:|:---:|---:|---:|---:|---:|---|
| 1 | **`muse-ember-1.1`** | **\$0.07 / \$0.35** | **`11 / 11` (100%)** | **6 / 6** | **5 / 5** (`1/F`, `10/T`, `10/T+err`) | \$0.0186 | \$0.00310 | **24.0 s** | **~\$14.5** | **Selected default:** perfect `11/11`, catches Thai chart `s1err` independently, 36% faster & 12% cheaper than MiniMax |
| 1 | `minimax-m3.1-flash` | \$0.15 / \$0.60 | **`11 / 11` (100%)** | **6 / 6** | **5 / 5** (`1/F`, `10/T`, `10/T+err`) | \$0.0210 | \$0.00350 | 32.6 s | ~\$16.4 | Strong backup (`11/11`), slower than `muse-ember-1.1` |
| 3 | `mimo-v2.6-flash` | \$0.14 / \$0.28 | `10 / 11` | 5 / 6 | **5 / 5** (`1/F`, `10/T`, `10/T+err`) | **\$0.0064** | **\$0.00107** | 30.1 s | **~\$5.0** | Best ultra-budget fallback (3× cheaper, zero false rejects in Round 2) |
| 4 | `qwen3.8-flash` | \$0.15 / \$0.47 | `10 / 11` | 5 / 6 | **5 / 5** (`2/F`, `10/T`, `10/T+err`) | \$0.0162 | \$0.00270 | 34.7 s | ~\$12.6 | Qwen-family (less family diversity vs Stage 2 Qwen4) |
| 4 | `longcat-2.5` | \$0.30 / \$1.20 | `10 / 11` | 5 / 6 | **5 / 5** (`2/F`, `10/T`, `10/T+err`) | \$0.0314 | \$0.00523 | 28.9 s | ~\$24.5 | Priciest of the `10/11` group |
| 6 | `subq-savant-1.5` | \$0.10 / \$0.50 | `9 / 11` | 5 / 6 | 4 / 5 (`V2: 9/False`) | \$0.0079 | \$0.00132 | **13.1 s** | ~\$6.2 | Fastest, but false-rejected valid `V2` visual extension |
| 6 | `glm-5.3-flash` | \$0.15 / \$0.50 | `9 / 11` | 4 / 6 (`C: err=False`) | **5 / 5** (`1/F`, `10/T`, `10/T+err`) | \$0.0110 | \$0.00183 | 14.6 s | ~\$8.6 | Missed Thai chart legend error on `MM-5` |
| 6 | `kimi-k3.2-flash` | \$0.30 / \$1.20 | `9 / 11` | 5 / 6 | 4 / 5 (`V2: 7/False`) | \$0.0219 | \$0.00365 | 17.9 s | ~\$17.1 | Over-strict on `V2` valid visual extension (would inflate Stage 2 retries) |
| 9 | `hy4-flash` | \$0.07 / \$0.28 | `8 / 11` | 4 / 6 (`A: 9/False`) | 4 / 5 (`V2: 8/False`) | \$0.0117 | \$0.00195 | 37.7 s | ~\$9.1 | Over-rejects valid PASS turns |

---

## 4. Decision & Rationale

- **Primary Stage 3B Judge:** **`opencode-go/muse-ember-1.1`**
  - **True 3-family separation:** Stage 1 (`deepseek-v4.1-flash`) → Stage 2 (`Qwen4 v4`) → Stage 3B (`muse-ember-1.1`).
  - **100% accuracy (`11/11`) across all 4 visual modalities:** Thai bar charts, dark pixel-sandbox UI clipping, SVG circuit diagrams, and isometric 2D game dashboards.
  - **Zero false rejections on valuable extensions (`V2 = 10/True`)** while catching subtle visual lies (`V1 = 1/False`) and honoring Ground-Truth Override (`V3 = 10/True, stage1_factual_error=True`).
  - **Fastest and cheapest among `11/11` models:** `24.0 s`/turn (`36%` faster than `minimax-m3.1-flash`) at `\$0.07/\$0.35` per 1M tokens (estimated `~$14.5` for all `4,682` combined `v5 + v5.1` turns).
- **Backup Judges:**
  1. `opencode-go/minimax-m3.1-flash` (`11/11`, if `muse-ember-1.1` hits rate/availability issues).
  2. `opencode-go/mimo-v2.6-flash` (`10/11`, `~$5` full batch, if minimizing API budget).
