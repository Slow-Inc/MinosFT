# MinosFT

LoRA SFT / Post-Training (และ conditional Stage 2 DPO/ORPO) pipeline สำหรับ**ดัน `Qwen4-35B-A3B` ไปให้สุดเพดานความรู้ที่มันมีอยู่แล้วจาก Pre-Training** ด้วยการ**ปรับพฤติกรรมและนิสัยการทำงานใหม่ (Behavior & Policy Post-Training)** ไม่ใช่การยัดความรู้ใหม่ — เพื่อ**นำอาการคิดวนในหัวและ AI-slop ของตระกูล Qwen ออก**, ถ่ายทอด **Taste การออกแบบ Frontend / 3D / Library และวินัยการทำงานแบบ Claude (`Opus 5.6` + `Fable 5.2` Co-Tier 1 Keep-All + `Opus 5.5`)**, ใช้ **ภาษาไทย/อังกฤษที่เคลียร์และเป็นธรรมชาติแบบ `Fable 5.2 + Opus 5.6 + Gemini 4`**, ปลอด CJK leakage และไม่ทำให้ความสามารถ reasoning เดิมเสื่อม

> **ปรัชญาหลัก (Core Mission):** `Qwen4-35B-A3B` มีความรู้และความฉลาดพื้นฐานสูงอยู่แล้ว (`56.8B` gross = `35B` MoE + `20B` Engram + `2B` MTP, `3B` active, 1M context, VL) แต่คอขวดคือ *นิสัยตอนทำงานจริง* (คิดวน 60k–137k chars, ไม่ออกแรงตรวจงาน, Landing Page ติด AI-slop, ปั้น 3D ลอย) ถึงจะมีเพดานของพารามิเตอร์ แต่เป้าหมายของ MinosFT คือ**ปลดล็อกและดันศักยภาพแฝงจาก Pre-Training ออกมาให้สุดด้วย Post-Training ที่สะอาดและแม่นยำ**

> **ที่มาของชื่อ:** อ้างอิงจาก **Minos** ในตำนานกรีก (ผู้พิพากษาชี้ขาดและเจ้าแห่งเขาวงกต) สะท้อนเป้าหมายสองอย่างของโปรเจกต์คือ *ตัดสินผลจากหลักฐานจริงที่ Tool คืนกลับมา* และ *พาโมเดลออกจากเขาวงกตของการคิดวน*

> **Canonical policy (2026-12-29) — [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md):** Tier = task-demand **T0–T3 per assistant turn**; **effort is a ceiling/trigger**; no teacher model is fixed to a Tier; benchmark logs are training data for weak areas incl. Frontend/3D/Taste/UX/UI (not held-out eval); `swe_behavior` and `taste_frontend_3d` are separate primary quotas; held-out eval uses new external suites/prompts/codebases. Supersedes fixed-model 3-tier mapping, training benchmark exclusion, and combined SWE/Taste quota. Raw selection for the next rebuild uses **frozen raw-selection rubric v1.12** in the [Coder behavior target audit](docs/research/2026-12-30-coder-behavior-target-audit.md) (B26–B43 + extension clauses; docs-only, 2026-12-30).

---

## 1. เป้าหมายหลัก 5 ข้อ (5 Core Goals)

โมเดลสาย reasoning มักเสีย token ไปกับการเดาไฟล์ จำลอง output ของคำสั่ง คิดวนใน `<think>` แม้กับคำถามง่ายๆ หรือหลุดตัวอักษรจีนปนในข้อความไทย/อังกฤษ MinosFT จึงวางเป้าหมายหลัก 5 ข้อที่ต้องผ่านพร้อมกัน:

1. **Tool-first, Iterative & Design Taste แบบ Claude (`Fable 5.2` + `Opus 5.6`)**
   - เรียก Tool เพื่ออ่านไฟล์/รันคำสั่งและสังเกตผลจริงแบบ `write -> observe -> edit -> verify` และ**นำนิสัยการคิดวน/ทดในหัวของตระกูล Qwen ออก**
   - ถ่ายทอด **Taste การออกแบบ (Architecture, UI, Edge-case & Testing discipline)** จาก **Claude โดยเฉพาะ `Fable 5.2` และ `Opus 5.6`** พร้อมยิง **parallel tool calls** เมื่อคำสั่งอิสระต่อกันเพื่อลดจำนวนรอบและ latency
   - **Root-cause & autonomous discovery:** เจอบัคต้อง reproduce → trace ถึง root cause → แก้ที่ต้นเหตุ → verify/regression; Write/Edit ต้องครบตั้งแต่ครั้งแรก ไม่ปล่อย patch chain จน context บวม; และต้องคิดต่อยอด/search **hidden bug / hidden task** ที่ prompt ไม่ได้ระบุได้จาก repo/tests/docs/หลักฐาน โดยไม่เดาและไม่ทำ scope creep — เป้าหมายคือ Fullstack Engineer ที่ไว้ใจได้หลายแกน
2. **Adaptive Thinking (T0–T3 task-demand — ไม่ fix model ต่อ Tier, ไม่ตัด `<thinking>` ทิ้งดื้อๆ)**
   - **T0–T3 คือระดับความต้องการของงานต่อ assistant turn** (task + prompt + context): T0 direct/trivial → ตอบ/ลงมือทันที; T1 routine read-only/short command → คิดสั้น; T2 complex-local/verify/error recovery → คิดเท่าที่จำเป็น; T3 deep/architecture/risky → วางแผนละเอียดตามหลักฐาน; dynamic **escalate/de-escalate** เมื่อเจองานยากขึ้นหรือกลับ routine
   - **Effort เป็นเพดาน/ตัวกระตุ้น ไม่ใช่ข้อบังคับ:** งานง่ายต้องคิดสั้นแม้ใช้ High/xHigh; forward-only, decision-complete, ไม่วน/ไม่ restate; **ไม่ fix teacher model ต่อ Tier** — Fable 5.2 = High, Opus 5.6 = High (`o01`–`o05`) / xHigh (`o06`–`o35`, Awwwards, Underspecified), Opus 5.5 = mostly Medium + occasional High; เก็บ `effort` แยก (`unknown` ได้) และ annotator ไม่ใช้ model/effort เป็น Tier feature
   - **Deterministic Tier annotator + evidence:** `scripts/v5_distill/adaptive_tier.py` ต่อเข้า `curate_v5_2.py`; fields `task_tier`, `tier_phase`, `tier_transition`, `tier_turns`, `effort`/`source_effort`/`effort_evidence`, `source_kind`, `benchmark_pack`, `task_family`, `primary_quota_group`; เกณฑ์หลักคือ behavior gate (decision-complete/forward-only) + envelope จากข้อมูลจริง; manual audit ยัง pending ก่อน freeze; curation pipeline v1.12 (`rubric_v1_12.py` + `curate_v5_2.py`) เพิ่ม `behavior_tags`/`primary_behavior`/`rubric_version`, annotations (`keep_reason`/`reject_reason`/`evidence_spans`/`review_only`), route gates, coverage/floors และ quota summary แล้ว (preview path เดิมยังใช้ได้)
   - **Data & eval:** real project logs = SWE/deep-codebase core; benchmark logs (Frontend/3D/Taste/UX/UI และ weak areas อื่น ๆ) = **training data** (`exclude_benchmark: false`) ไม่ใช่ held-out; **Taste/SWE แยก primary quota** — `swe_behavior` (~75–85% tokens) และ `taste_frontend_3d` (~15–25% tokens); Taste นับใน SWE behavior coverage/eval แต่ไม่ double-count; held-out eval = **ชุดใหม่ภายนอก suites/prompts/codebases**; one Base + one LoRA run เป็น constraint ไม่ใช่ข้อพิสูจน์ว่าดีกว่าหลายรุ่น; รายละเอียด: [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md); **raw selection ใช้ frozen rubric v1.12** (B26–B43/extensions รวม `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback`; ขยาย `B22.clean`) จาก [Coder behavior audit](docs/research/2026-12-30-coder-behavior-target-audit.md)
3. **Error Recovery**
   - เมื่อเจอ `is_error` หรือ command failure โมเดลต้องอ่าน error จริงจาก Tool output แล้วแก้จุดผิดพลาดจนผ่าน แทนการเดาซ้ำหรือเรียกคำสั่งเดิมวน
4. **Zero CJK Leakage & Natural Thai Prose**
   - ข้อความตอบกลับและ `<think>` ในงานภาษาไทยและภาษาอังกฤษต้องไม่มีตัวอักษรจีน/เกาหลี/ญี่ปุ่น (CJK + Hangul + Kana) หลุดปนเข้ามา
   - **นโยบายแหล่งภาษา (Prose Source Policy — ไทย + อังกฤษ):** จัดลำดับคุณภาพภาษา (Language Priority — คนละชุดกับ Adaptive Thinking Tier T0–T3) เป็น **Tier 1 (อันดับ 1 — เหนือกว่า Gemini 4):** **`Fable 5.2`** (ตอบเคลียร์ ตรงประเด็น ไม่ติดอวยและไม่แข็ง) → **Tier 2 (เทียบเท่ากัน):** **`Opus 5.6`** ≈ **`Gemini 4 Neon` / `Gemini 4 Carbon`** *(ตั้งแต่ `#86` Gemini 4 ทุกรุ่นเป็นข้อมูลภาษาเท่านั้น: สอนเฉพาะคำตอบร้อยแก้วที่ไม่มี tool และไม่สอน `<think>` ของมัน)* → **Tier 3:** `Gemini 4 Helium` > `Hydrogen` และยังคงคัด Thai prose จาก `Opus 5.5`, `Sonnet 5.6`, Claude รุ่นเก่าออก (`<think>` ที่มีภาษาไทยของ `Fable 5.2` / `Opus 5.6` ถูกสอนตามที่เขียน ส่วนของ `Opus 5.5` / Sonnet ถูกแทนด้วยคำแปลอังกฤษกระชับจาก `scripts/05_translate_claude_thinking.py` `apply` ก่อนเข้า `03`, `#78`)
5. **No Regression on Base Reasoning**
   - คงความสามารถ reasoning พื้นฐานของ `Qwen4-35B-A3B` ด้วย **conservative LoRA** + **Pure Reasoning Anchor (`144` ข้อที่ `Opus 5.6` เขียนใหม่แทน `qwen4-self`; ถูกเลือกเข้า `processed_r2g_v3_1` `108` ข้อ โดยนับอยู่ใน slice `trivial` เพราะเป็นคำตอบที่ไม่มี tool และไม่มี `<think>`)** + **Stochastic Q8_0 GGUF merge**

---

## 2. เป้าหมายและสภาพแวดล้อม

| รายการ | รายละเอียด |
| :--- | :--- |
| **Base model** | `Qwen4-35B-A3B` (`56.8B` gross = `35B` MoE + `20B` Engram + `2B` MTP, `3B` active, native 1M context, VL · DeepSWE v1.1 `61.8`, GPQA `~86.9%` (vendor-reported; see [benchmark evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md)), WebDev Arena `~1565 Elo`) |
| **Teacher sources** | 3 แหล่งหลัก (**Claude + Gemini 4 ล้วน 100%**): `claude` (**`Opus 5.6` = `Fable 5.2` Co-Tier 1 `2.0` Keep-All** — language/model priority, not Adaptive Thinking Tier; `Opus 5.5` Keep-All, `Sonnet 5.6`), `antigravity` (Gemini 4), `gemini_enterprise` (Gemini 4 Neon/Carbon) — ตั้งแต่ `#86` สองแหล่งนี้เป็นข้อมูลภาษาเท่านั้น เพราะ `<think>` สอนจากโมเดล `claude-*` เท่านั้น *(ตัด `codex`/`opencode` GPT ออกแล้วใน PR `#58`)* — **Keep-All** ในเอกสารนี้หมายถึงโมเดลที่ได้รับการคุ้มครอง (`protected_models`): ไม่ติดเพดานต่อ prompt, สัดส่วนต่อ session และ single-step cap แต่ตั้งแต่ `#80` ทุกโมเดลรวมกลุ่มนี้เก็บตัวอย่างที่ใช้ tool ได้ไม่เกิน `10` ตัวต่อ session |
| **Training method** | Stage 1: Conservative LoRA/QLoRA SFT (`Round 2g`) -> Conditional Stage 2: DPO/ORPO เฉพาะกรณี eval พบ loop คงเหลือ |
| **Target harnesses** | Deepseek Harness, OpenCode Browser, `Strata-xeno`, `xeno-skills` |
| **Local hardware** | Intel Core i5-13500, RTX 4070 Super 12GB + RTX 5060 Ti 16GB (VRAM รวม 28GB), DDR5 48GB (ใช้รันโมเดล; การเทรนรันบนเครื่องเช่า — RunPod ตั้งแต่ 2026-12-26, การ์ด 48 GB ขึ้นไป รอผล probe: QLoRA rank 16 บน GGUF `UD-Q4_K_XL`, `--max-tokens 32768`) |

---

## 3. ชุดข้อมูลเทรนและสถานะการเก็บข้อมูล (อัปเดต 2026-12-31; v5.2 final dataset พร้อม/frozen — v4 เป็นชุดก่อนหน้า)

> **v5.2 final dataset frozen (2026-12-31, #119/#120/#151):** `data/processed_r2g_v5_2/` is built and frozen as the final training set — `train.jsonl` **1,513 rows** / 73,158,824 B / sha256 `e085340a52da62d2c272a0e330ddef8f1358cbb02b7c540074c3f598089e67c8`; `val.jsonl` **117 rows** / 645,293 B / `edf53fd8eaf313ea008aa323b10a7bb4542369539465063be68ade3f3270edd7`; `manifest.json` 42,054 B / `b9f82d9bf6e0c26fcc17c529aa89281d7c99f27f430bde3ebdc21058869671fb`; `images/` 366 files. `check_dataset` passes with `data/interim/qwen4_tokenizer_compat`, `32768`, `--forbid-empty-thinking`, and either `data/interim/images_v7` or packaged `images/`: train **18,614,389 tokens** (median 4,516; 4,737,861 trained / 25.5%; 387 pictures / 236,026 pads); val 144,262 tokens / 56,245 trained (39.0%). Developer decisions: use all useful local data in this one set; **no next round / no post-training dataset adjustment**; **keep Claude Code tools and Claude-specific material** (do not filter rows or trained tool calls; incidental Claude Code usage is a benefit); goal = **usable and trustworthy Coding Agent, not merely smart**; `val.jsonl` is a **legacy loss monitor only, not held-out**; **new separate held-out test set to be found/built** (not from training logs or old val), frozen before training, then one Base-vs-v5.2 eval pass. Earlier val/trim/filter/rebuild proposals are withdrawn. Report: [2026-12-31-v5.2-final-dataset-and-eval-decisions.md](docs/reports/2026-12-31-v5.2-final-dataset-and-eval-decisions.md). Earlier v5.2 status lines below are historical.
>
> **v5.2 status (2026-12-30):** v5.2 CPU-phase pipeline/curation + Adaptive Thinking Tier annotator รวมเข้า `main` แล้ว (PR #122/#124/#125); `data/processed_r2g_v5_2` **ยังไม่ถูก build** — preview evidence ที่มีอยู่เป็น **pre-policy** (ตัด benchmark) และไม่ใช่ final; canonical policy: [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md); **Coder behavior gap audit + frozen raw-selection rubric v1.12 (2026-12-30):** B26–B43 + extensions (incl. v1.12 `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback`; expanded `B22.clean`) in [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md); **selection readiness audit** of the cleansed 563-row round1 selection in [readiness report](docs/reports/2026-12-30-v5.2-selection-readiness-audit.md) (ready for CPU re-curation; NOT ready for server/training). **Language/support round 1 (2026-12-30, #151):** built **500 tool-free rows / 170,474 tokens** (Gemini 4 385 rows / 137,382; Opus 5.6 115 / 33,092; Fable 5.2 0; Opus 5.5 0) in gitignored `data/analysis/audit_2026-12-28/v5_2/language_support_round1/`; row target met, token target 0.5–0.7M **not** met (1.23%; clean primary ceiling 1,463 rows / 368,269 tokens = 2.62%). Fable 5.2 and Opus 5.5 had no clean **tool-free language** prose; **Fable Benchmark remains in the behavior selection (59 rows / 1,240,890 tokens / 34 sessions)** — the 0 applies only to language/support. Legacy v5 tool schemas inflated 1,212 rows from 295,515 to 491,153 tokens; 7 Opus 5.6 prose rows currently in behavior selection labelled `reasoning` need re-triage. Details: [language/support report](docs/reports/2026-12-30-v5.2-language-support-slice.md). **Report-style language round 1 (2026-12-30, #151):** expanded primary report-style to **91 rows / 92,916 tool-free tokens** from Opus 5.6 (56 rows / 53,146) and Fable 5.2 (35 / 39,770) benchmark final reports in `data/analysis/audit_2026-12-28/v5_2/language_support_report_style_round1/` (sha `e94ecd5b…`; pilot 30 + 61 new; 76 EN / 15 TH); combined language/support **591 rows / 263,390 tokens (1.89%)**; primary report-style exhausted; remaining primary reserve 963 rows / 197,795 (all still only ~461k / 3.26%, short rows), Opus 5.5 English fallback authorised only after primary exhaustion but thin (17 clean reports ≥500 chars, ~10–22k tokens; Thai disallowed); [round-1 report](docs/reports/2026-12-30-v5.2-report-style-language-round1.md) and [pilot record](docs/reports/2026-12-30-v5.2-report-style-language-pilot.md). **Decision (2026-12-30): no more raw collection; language/support closed at 591 rows / 263,390 tokens (1.89%) — target 0.5–0.7M NOT met, shortfall accepted because language is not the main goal. Focus = Full Stack SWE / B1–B44, quality/density over volume.** Behavior selection remains 563 rows / 13.70M; targeted fill NOT started; gap register: [2026-12-30-v5.2-behavior-gap-register.md](docs/reports/2026-12-30-v5.2-behavior-gap-register.md) (31 targets below lower primary target, +295 primary to lower; B44 missing 12; 50/65 extension tags zero; micro 38 vs 240–300; mega 7 shortfalls). docs-only/data-only, no new raw/API/GPU/model test; `data/processed_r2g_v5_2` still not built. **Targeted-fill round 1 (2026-12-30, later same day, #151/#112):** rubric **v1.13 + B44 + role gate** implemented; candidate selection **609 rows / 15,036,613 tokens** = base 563 / 13,698,069 + **46 new rows / 1,338,544 tokens** (B44 13, B28 8, mega 25; 935 via B28 row 2058) + **266 evidence-gated primary reassignments** + 4 manual B28 corrections. **B44 13 primary / 18 tag rows** (real-project main-agent only); **B28 12 primary, 12/12 trainable asks**. All parent lower-bound primary targets met **except B25 (3/12, 9 short; left short — no real-project evidence, not padded)**; 37 targets still below upper; mega 784/842 1 short each, 1101 2 short; 49/70 extension tags zero; micro-arcs 38; 10 fresh control-start rows flagged; B44/B28 exceed round1 caps in 1205/1206/1208 (max session share 4.27% < 6%). Candidate is provisional: full manual audit, queue rebuild/dedupe, CPU blindness, final build and server approval remain pending. Report: [2026-12-30-v5.2-behavior-targeted-fill-round1.md](docs/reports/2026-12-30-v5.2-behavior-targeted-fill-round1.md).

> **v5.2 candidate after real-SWE fill round 2 (2026-12-30):** **656 rows / 16,414,757 tokens** = round-1 609 / 15,036,613 + **47 real-project Claude windows / 1,378,144 tokens** (B25 12 real; B4/B6/B7/B9/B10 5 each; B18/B20 3 each; B41 4). All 44 parent lower bounds met; **B25 = 15 primary (12 real + 3 legacy benchmark)**, B25/B4 no longer benchmark-only; 9 targets at upper; **28 targets below upper (105 gap)**; benchmark-only left **B43**; still provisional before full manual audit/queue rebuild/final build. See [real-SWE round 2](docs/reports/2026-12-30-v5.2-real-swe-targeted-fill-round2.md) and [gap register](docs/reports/2026-12-30-v5.2-behavior-gap-register.md).

> **v5.2 final training candidate after final fill round 3 (2026-12-30, final — no next fill round):** **1,513 rows / 18,435,324 tokens** = **922 behavior rows / 18,171,934 tokens** (sha256 `358b5bf2…`; manifest `9a6d7dac…`) + **591 language rows / 263,390 tokens**. Behavior = 616 round-2 base rows / 15,454,107 tokens (40 benchmark rows / 960,650 tokens for B4/B18/B33/B25 dropped) + **306 new real rows / 2,717,827 tokens** (60 fixed real, 4 B28 asks, 242 micro-arcs). All 44 parent lower bounds pass; **42/44 targets at/above upper**; only **B1 19/20 (−1)** and **B34 6/12 (−6)** remain below upper; **0 benchmark-only targets**; B4/B18/B25/B33 real-only; B43 12 real + 31 benchmark; B28 16/16 trainable asks; B44 15 primary/20 tag rows main-only real; micro total 284 (≤6k); 22 workflow-harness rows flagged; 49/70 extensions zero; overlap policy 0 pairs >0.6; max session share 4.88% <6%. URL repairs: 16 metadata-only `http<REPO>` evidence spans and one language row (index 234) with two trained links. **`check_dataset` passed** on combined with `--images data/interim/images_v7 --forbid-empty-thinking` (1,513 examples; 18,432,101 encoded tokens; 387 pictures/236,026 pads). Combined train sha256 `91fc215e…`; final manifest `e11e5ce5…` (paths under gitignored `data/analysis/audit_2026-12-28/v5_2/final_fill_round3/`). Plan deviations: new micro 246 rows / 1,024,887 tokens is ~475k below the plan's 1.5M micro-token floor and 86.6% of new SWE rows vs the ≈60–70% guide; language 1.43% tokens; B1/B34 below upper. Tests: Git Bash T4 verify 709 passed, 1 skipped (plain PowerShell on this host: 708 passed, 1 skipped + 1 pre-existing WSL `test_setup_vm` env failure). Still pending before server/training: full manual semantic audit, final `03_filter_rebalance` rebuild + queue dedupe, CPU blindness, held-out/leakage, server/stage approval; no new raw/API/GPU/server/training. See [final fill round 3](docs/reports/2026-12-30-v5.2-final-fill-round3.md) and [gap register](docs/reports/2026-12-30-v5.2-behavior-gap-register.md).

**ชุดปัจจุบัน: `data/processed_r2g_v4` (สร้าง 2026-12-26, #98 และ #99)** — `1,915` examples (`1,673` train / `242` val), `16.4M` tokens, `4,199` เทิร์นที่สอน (`2,989` มี `<think>` ทั้งหมดเขียนโดย Claude: `Opus 5.6` `2,152`, `Fable 5.2` `528`, `Opus 5.5` `293`, Sonnet `16`), `off_share: 0.03` v4 เป็นชุดแรกที่มีรูป: ภาพหน้าจอ `1,598` ใบที่ `Read` ส่งกลับมา (`1,554` ไฟล์, `975,477` tokens, ไม่เกิน `6` ใบต่อ example) และ `575` เทิร์นที่สอนซึ่งตอบรูป (v3.1 ทิ้งเทิร์นแบบนี้ `1,173` เทิร์นเป็น `blind_picture`; v4 เหลือ `190`) รูปที่ผู้ใช้วางเองและรูปจาก browser จริงไม่ถูกเก็บ นอกจากนี้ v4 ไม่สอนเทิร์นที่อ้างข้อความซึ่งถูกตัดออกจากผลลัพธ์ของ tool (`truncated_context` `251`) และแผนที่ thinking ยาวเกิน `20,000` ตัวอักษรแต่ลงมือน้อย (`bloated_plan` `43`), เก็บช่วงเปิดของ session ไว้ใน example, แบ่ง `reasoning_effort` เป็นสี่ระดับ (`off` `1,210`, `low` `42`, `high` `437`, `xhigh` `226`) และ mask path แบบ Git-Bash (`/d/Github/...`) ซึ่ง v3.1 ยังมี `1,647` จุด (v4 `0`) log ของ repo นี้เองไม่เข้าชุด สัดส่วน tokens ตาม slice: `planning 50%`, `recovery 43%`, `tool 3.7%`, อีกสาม slice รวม `3.3%` นับเป็นจำนวน example คำตอบสั้นและภาษาคือ `1,221` จาก `1,915` `python -m train.check_dataset ... --images data/interim/images_v7` ผ่านที่ `32,768` tokens การเทรนชุดที่มีรูปต้องโหลด weight แบบ `bnb-4bit` พร้อม vision tower แทน GGUF (#100) ซึ่งเขียนแล้วแต่ยังไม่เคยรัน รายละเอียดอยู่ใน `DONE.md`

**ชุดก่อนหน้า: `data/processed_r2g_v3_1` (สร้าง 2026-12-26, #86 และ #93)** — `1,812` examples (`1,581` train / `231` val), `14.5M` tokens, `3,942` เทิร์นที่สอน (`2,726` มี `<think>` ทั้งหมดเขียนโดย Claude: `Opus 5.6` `1,814`, `Fable 5.2` `497`, `Opus 5.5` `308`, Sonnet `107`), `off_share: 0.034` v3.1 คือ v3 ที่ลบบรรทัดบอกความคืบหน้าของ thinking summary (เช่น `Still writing the code...`) ออกจาก `<think>` (#93): `1,650` examples เหมือน v3 ทุกข้อความ, `160` ต่างเฉพาะ `<think>`, `2` ถูกแทนด้วยอีก `2` จาก session เดียวกัน และ tokens ลดลง `6,668` ตัวเลขสัดส่วนในย่อหน้านี้วัดบน v3 ซึ่ง v3.1 ขยับได้ไม่เกิน `0.05` จุด Gemini 4 เหลือ `1,108` examples ที่เป็นคำตอบร้อยแก้วไม่มี tool และไม่มี `<think>` (`2.1%` ของ tokens) ส่วน tool-use example ของ Gemini `477` ตัวออกจากชุด (`left_out.thinking_not_taught`) ชุด `data/processed_r2g_v2` (`1,939` examples, `18.6M` tokens) ถูกแทนที่แล้ว ตัวอย่างที่ใช้ tool (`tool` / `recovery` / `planning`) ต้องมี `<think>`, สอนอย่างน้อย `0.3` ตัวอักษรต่อ token และไม่เกิน `10` ตัวอย่างต่อ session (ทุกโมเดล) session ใหญ่สุดกิน `2.1%` ของ tokens สัดส่วน tokens ตามที่มา: Underspecified `24.5%`, งานจริงของ Claude `20.5%`, Frontend `17.0%`, Awwwards `14.9%`, Fable benchmark `12.7%`, SWE-Bench-Real `4.7%`, Creativity `1.5%`, คำตอบสั้น/ภาษา `4.2%` (งานจริงบน Antigravity ซึ่งเคยเป็น `22.1%` ของ v2 ไม่อยู่ในชุดแล้ว) สัดส่วนตาม slice: `recovery 49%`, `planning 42%`, `tool 6%`, อีกสาม slice รวม `3.7%` แต่นับเป็นจำนวน example แล้วคำตอบสั้นและภาษาคือ `1,228` จาก `1,812` ก่อนเทรนต้องวัดหน่วยความจำและความเร็วที่ `--max-tokens 32768` บนการ์ด 48 GB ขึ้นไปก่อน (ดู `docs/OPEN-WORK-LEDGER.md`) รายละเอียดการ build อยู่ใน `DONE.md` ส่วนหัวข้อ `Snapshot เดิม` ด้านล่างเป็นชุดของ 2026-12-24 เก็บไว้อ้างอิงเท่านั้น

แหล่งข้อมูลที่เข้าชุด `Round 2g (v2)` เก็บครบทุกแหล่งแล้ว (ชุดรุ่นก่อน `data/processed_r2g` ของ 2026-12-24: `1,536` examples, `8.68M` tokens, `off_share: 0.30` ถูกแทนที่แล้ว):

| แหล่งข้อมูลของ `Round 2g (v2)` | สถานะ (2026-12-26) | บทบาทในชุดเทรน |
| :--- | :--- | :--- |
| **Claude Thai `<think>` Translation (`05_translate_claude_thinking.py`)** | ✅ เสร็จ (`2,211/2,211`, 0 skipped) | ใช้กับ `<think>` ภาษาไทยของ `Opus 5.5` / Sonnet เท่านั้น (`apply` ก่อน `03`, `#78`); ของ `Fable 5.2` / `Opus 5.6` สอนตามที่เขียน |
| **`Gemini 4 Neon` English Prose v2 (`ge_batch_runner.py`)** | ✅ เสร็จ (`265` ข้อ, คละ `xs/s/m/l`, 0 fixed labels) | ร้อยแก้วอังกฤษธรรมชาติ (แทน v1) |
| **`Fable 5.2` High Benchmark (`f01`–`f52` + `Voxel Pangoda 1`)** | ✅ เสร็จ (`42+` งาน, `704+` `<think>` turns) | Backend, Systems, Algorithms, Physics/Voxel 3D + ภาษา #1 |
| **`Opus 5.6` Pure Reasoning Anchor (`r01`–`r12`)** | ✅ เสร็จ (`144/144` ผ่านตัวตรวจคำตอบซึ่งอยู่ในโฟลเดอร์ benchmark นอก repo, 0 rejected; เลือกเข้าชุด `108` ข้อ นับอยู่ใน slice `trivial`) | แทนที่ `qwen4-self` ทั้งก้อน กัน regression โดยไม่ติดสไตล์ตำรา |
| **`Opus 5.6` `xHigh` One-Liner CoT (`u01`–`u20`)** | ✅ เสร็จ (`20` sessions ในชุด, `24.5%` ของ tokens) | สอนคิดต่อยอดเอง (Self-Briefing CoT) จาก prompt สั้น 1 ประโยค |
| **`Opus 5.6` `xHigh` Awwwards & Library Mastery (`a01`–`a14`)** | ✅ เสร็จ (`14` sessions ในชุด, `14.9%`) | `GSAP`, `Matter.js`, `Framer Motion`, `Radix`, `TanStack`, `React Flow`, `R3F Postprocessing`, `Zod`, `PixiJS` |
| **`Opus 5.6` `xHigh` Frontend + 3D Modeling (`o01`–`o35`)** | ✅ เสร็จ (`34` sessions ในชุด, `17.0%`) | 7 แนวดีไซน์ Modern UI + Procedural 3D (ห้ามปั้นลอย, ตรวจ 4 มุม) |
| **`Opus 5.6` / `Fable 5.2` Non-Coding Creativity (`c01`–`c30`)** | ✅ เสร็จ (`19` sessions ในชุด, `1.5%`) | Brainstorming, Product Ideation, Copywriting, Storytelling ไร้ cliché |
| **`Opus 5.6` SWE-Bench-Real** | ✅ เสร็จ (`20` sessions ในชุด, `4.7%`) | หา hidden task และ hidden bug จริงใน repo จริง |
| **งานจริง (`claude` + `antigravity`)** | ✅ อยู่ในชุด (Claude `33` sessions `20.5%`; งานจริงบน Antigravity ออกจากชุดตั้งแต่ `#86` เพราะ tool use ของ Gemini ไม่ถูกสอน เหลือเฉพาะคำตอบร้อยแก้ว) | งานประจำวันจริง: อ่าน แก้ ตรวจ และแก้ error |
| **Holdout Eval (ห้ามใส่เข้า Train)** | 🔒 กันแยกไว้ | ชุดใหม่ภายนอก suites/prompts/codebases ตาม [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md) (2026-12-29); ตัวอย่างเดิม `ohmiler/01-VOID` & `07-NOCTURNE`, `Bug Hunt Benchmark`, `eval/harness_eval.py` (8 เกณฑ์) — ห้ามใช้ collection benchmark logs เป็น held-out eval |

### Snapshot เดิมก่อน Rebuild (`data/processed_r2g` — 2026-12-24, อ้างอิงเท่านั้น)

| Slice | Target Share / Floor | Examples | Tokens | Single-Step Share (cap ≤ 25%) | สถานะ |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `tool` | `45%` (`4.50M` tok) | 333 | 4,501,416 | `11.4%` | `short_by: 0` (PASS) |
| `recovery` | `25%` (`2.50M` tok) | 172 | 2,502,976 | `10.5%` | `short_by: 0` (PASS) |
| `planning` | `15%` (`1.50M` tok) | 120 | 1,394,346 | `23.3%` | รวม `65` Enterprise progressive planning (PASS) |
| `reasoning` | `5%` (Pure Anchor) | 123 | 68,499 | — | `qwen4-self` + tool-free anchor |
| `trivial` | `5%` / `min 300 ex` | 397 | 65,910 | — | `examples_short_by: 0` (PASS) |
| `language` | `5%` / `min 300 ex` | 391 | 148,506 | — | `examples_short_by: 0` (PASS) |
| **Total** | **100%** | **1,536** | **8,681,653** | — | **`max_tokens: 16,384` (0 over-cap), `max_session: 299,687` (≤ 300k PASS)** |

### สัดส่วน Tokens แยกตาม Source (`data/processed_r2g`)

ตารางนี้และตารางด้านบนคือตัวเลขที่บันทึกไว้เมื่อ 2026-12-24 โฟลเดอร์ `data/processed_r2g` ถูก build ซ้ำหลังจากนั้น และวัดจากไฟล์บนเครื่องเมื่อ 2026-12-26 ได้ `1,764` examples, `8,757,280` tokens (`codex` `692,289` = `7.9%`, `opencode` `62,387` = `0.7%`) ชุดที่ใช้เทรนคือ `data/processed_r2g_v2` ซึ่งไม่มีทั้งสอง source นี้

| Source | Tokens | สัดส่วน | บทบาทในชุดเทรน |
| :--- | ---: | ---: | :--- |
| `claude` | 5,226,247 | 60.2% | Tool execution, Error Recovery, Multi-step `edit->verify` + `1,302` English `<think>` turns (`759` แปลจากไทยด้วย `05_translate_claude_thinking.py`, `543` เป็นภาษาอังกฤษเดิมของ Claude) |
| `antigravity` | 2,582,290 | 29.7% | Gemini 4 (`Neon = Argon > Helium > Hydrogen`) parallel tool batching, progressive thinking และภาษาไทยธรรมชาติ (ในชุดเก่านี้; ตั้งแต่ `#86` เหลือเฉพาะภาษา) |
| `codex` | 573,421 | 6.6% | GPT-5.6/6 CLI & exec trajectories |
| `gemini_enterprise` | 172,327 | 2.0% | `Gemini Neon` / `Carbon` curated Thai prose, trivial calibration, progressive planning และ thinking backfill (ในชุดเก่านี้; ตั้งแต่ `#86` เหลือเฉพาะภาษา) |
| `qwen4-self` | 64,981 | 0.7% | Pure Reasoning Anchor กัน regression |
| `opencode` | 62,387 | 0.7% | GPT-5.6-sol / luna tool trajectories |

**ผลตรวจความสะอาดของชุด 2026-12-24 (Audit Gates — PASS ทุกข้อ; สำหรับ `processed_r2g_v2` เกณฑ์ `Thai ใน <think> = 0` และ `non-Gemini Thai prose = 0` ไม่ใช้แล้ว เพราะ `<think>` และร้อยแก้วภาษาไทยของ `Fable 5.2` / `Opus 5.6` ถูกสอน — ผลตรวจของชุดใหม่อยู่ใน `DONE.md`):** `CJK / Hangul / Kana = 0`, `Thai ใน <think> = 0`, `non-Gemini Thai prose = 0`, `flattery = 0`, `examples_input.invalid = 0`

*(สำหรับผลสแกน log ดิบตั้งต้นจาก `scripts/01_audit_logs.py` — `1,409` ไฟล์, `4,493.84 MB`, `76,584` tool calls — ดูรายละเอียดใน [docs/audit_report.md](docs/audit_report.md))*

### นโยบายการคัดออก (Explicit Exclusions ใน `configs/filter_rules.yaml`)

- **Global model denylist (ห้ามใช้เป็น teacher เด็ดขาด):** `DeepSeek` (`deepseek*`), `GLM` (`glm*`, `*glm*`), `Qwen3.8` (`qwen3.8*`, `qwen38*`), **`GPT` (`gpt-*` — ตัด `codex` และ `opencode` ออกทั้งหมด ณ 2026-12-25 เพื่อให้นิสัยการคิดและการเรียก Tool เป็นเนื้อเดียวกัน 100% เฉพาะ Claude + Gemini 4 ล้วน)**, โมเดลฟรี/ทดลอง (`space-bunny*`, `muse-spark*`, `kimi*`), โมเดล Gemini ต่ำกว่า 4 (`gemini-1*`, `gemini-2*`, `gemini-3*`), `<synthetic>` และ `<unknown>` — ยกเว้น Gemini ต่ำกว่า 4 ที่ใช้ได้**เฉพาะการเทรนภาษา** (ดู [ADR 0002](docs/adr/0002-pre4-gemini-language-only.md))
- **`gemini_cli` ถูกปิดใช้งาน (`enabled: false`):** ไฟล์ทั้งหมด `5,102` ไฟล์ในแหล่งดังกล่าวเป็น metadata ของ `a2a-serv` โดยมี `0` chat sessions
- **นโยบายภาษา (Prose Source Policy ใน `configs/filter_rules.yaml`):** ลำดับคุณภาพภาษา (Language Priority — คนละชุดกับ Adaptive Thinking Tier T0–T3) คือ **Tier 1: `Fable 5.2`** > **Tier 2: `Opus 5.6` ≈ `Gemini 4 Neon/Carbon`** > **Tier 3: `Helium > Hydrogen`**; ยังคงตัด Thai prose จาก `Opus 5.5`, `Sonnet 5.6`, Claude รุ่นเก่า, `codex`, `opencode` ออก `<think>` ภาษาไทยของ `Fable 5.2` / `Opus 5.6` สอนตามที่เขียน ส่วนของ `Opus 5.5` / Sonnet แทนด้วยคำแปลอังกฤษกระชับจาก `scripts/05_translate_claude_thinking.py` `apply` (คำแปลเขียนโดย Gemini Neon แต่เนื้อความเป็นของ Claude: developer ยืนยันให้เก็บไว้เมื่อ 2026-12-26, `365` เทิร์นในชุด) ตั้งแต่ `#86` `<think>` สอนจากโมเดล `claude-*` เท่านั้น (`examples.thinking_models`)
- **Domain Rebalance (ฝั่ง `claude`):** ลดน้ำหนักโปรเจกต์สาย C++/CUDA research (`mip-research`, `Dynamic-KVCache` ที่กินพื้นที่ 81.0% ของ bytes ดิบ) เหลือ `0.45` และเพิ่มน้ำหนักให้ `OrionFX`, `Lynos`, `Agentic-Management` และ `xeno-skills` (ตั้งแต่ `#80` น้ำหนักเหล่านี้กำหนดลำดับการเลือก ไม่ได้กำหนดสัดส่วน: ตัวอย่างที่ใช้ tool `774` จาก `817` ตัวที่ผ่านกฎสามข้อถูกเลือก ขนาดของชุดมาจาก `min_taught_chars_per_token` และเพดานต่อ session)

---

## 4. Pipeline การเตรียมข้อมูล, การเทรน และการวัดผล

### 4.1 Data Pipeline & 6-Slice Data Mix

1. **Audit (`scripts/01_audit_logs.py`) — เสร็จแล้ว**
   สตรีมสแกน read-only ทุกแหล่งที่เปิดใช้ใน `filter_rules.yaml` (`codex` / `opencode` ปิดแล้ว) แยก allowed/excluded models, ตรวจคุณภาพ `<think>` (progressive vs redundant loop), นับ redundant tool calls, `tool_result > 20k`, base64, compact markers และ `mcp__*` tools โดยไม่หลุด local path หรือเนื้อหา log ดิบลงรายงาน
2. **Sanitize, CJK-Leakage Filter & Normalize (`scripts/02_redact_normalize.py`)**
   - ตัด `progress` / `file-history-snapshot` / `api-request-blob` / base64 image ทิ้ง
   - ล้าง secret, API key, token และ normalize local path เฉพาะเครื่องให้เป็น path กลาง
   - **CJK-leakage filter:** ตรวจจับเทิร์นที่มีตัวอักษรจีน/เกาหลี/ญี่ปุ่นหลุดปนในคำตอบภาษาไทย/อังกฤษ แล้วเก็บไว้เป็นบริบทโดยไม่สอน (#74) พร้อมเปิดรับ Thai prose ระดับโมเดลเฉพาะ `claude-fable-*` และ `claude-opus-5-6*`
   - แปลงเข้า chat template และ tool-call format ของ `Qwen4-35B-A3B`
3. **Segment, Truncate, Filter & 6-Slice Rebalance (`scripts/03_filter_rebalance.py`)**
   - หั่น long session ตาม compact/task boundary, จำกัด `max_tokens: 32,768`, ตัวอย่างที่ใช้ tool ต้องมี `<think>` + `min_taught_chars_per_token: 0.3` + `max_examples_per_session: 10` (`#80`), `max_examples_per_prompt: 5` สำหรับตัวอย่างที่ไม่ใช้ tool (พร้อมแยก split ด้วย union-find ไม่ให้ prompt ซ้ำหลุดทั้ง train/val, `#40`), และตัด `tool_result` ให้เหลือ `3,000` chars (`examples.max_tool_result_chars`; ขั้น `02` ตัดที่ `20,000` chars โดยเก็บหัว `8k`, ท้าย `8k` และบรรทัด error สำคัญมาก่อนแล้ว)
   - ประกอบชุดเทรนแบบ **6-Slice Balanced Data Mix** พร้อม multi-step weighting (`edit->verify 4.0x`, `error->fix->verify 6.0x`, `3+ steps 2.0x`) และ `max_single_step_share: 0.25` — ตัวเลขในวงเล็บของแต่ละ slice คือค่าตั้งใน `slice_shares` ซึ่งตั้งแต่ `#80` กำหนดขนาดเฉพาะ slice ที่ไม่ใช้ tool และน้ำหนัก multi-step กำหนดลำดับของผู้สมัคร ไม่ได้กำหนดสัดส่วน (สัดส่วนจริงของ `processed_r2g_v2`: `recovery 49%`, `planning 43%`, `tool 6%`, อีกสาม slice รวม `2.8%`):
     1. **`tool` (`45%`):** Tool-first, Frontend/3D/Libraries & Parallel Batching trajectories
     2. **`recovery` (`25%`):** ตัวอย่างที่มีคำสั่งล้มเหลวและเทิร์นของโมเดลหลังจากนั้น (`is_error -> observe -> fix`, จะตรวจซ้ำสำเร็จหรือไม่ก็อยู่ slice นี้)
     3. **`planning` (`15%`):** Complex Progressive Planning & CoT Self-Briefing trajectories
     4. **`reasoning` (`5%`):** Pure Reasoning Anchor (`Opus 5.6` เขียน `144` ข้อแทน `qwen4-self`; ทั้ง `144` ข้อถูกจัดเป็น slice `trivial` และถูกเลือก `109` ข้อ ส่วน slice `reasoning` ในชุดที่ build มี `14` examples ซึ่งไม่ใช่ anchor) กัน regression
     5. **`trivial` (`5%` / `min 300 ex`):** Trivial-prompt Calibration (`<think>` ว่างหรือสั้นมาก)
     6. **`language` (`5%` / `min 300 ex`):** Natural Thai/English prose จาก `Fable 5.2`, `Opus 5.6` และ `Gemini 4` (`v2` EN + TH)
   - รองรับ `--examples` (กรอง source ที่ปิด/denylist อัตโนมัติ) พร้อมแยก `train` / `val` ทั้งระดับ session และ opening prompt

### 4.2 Two-Stage Training Strategy

- **Stage 1 — Conservative LoRA / QLoRA SFT (`train/run_lora.py`):** เทรน LoRA adapter บน 6-Slice Data Mix ด้วย rank และ learning rate แบบ conservative เพื่อปลดล็อกพฤติกรรม Tool-first / Adaptive Thinking / Frontend Taste โดยไม่ทำลายน้ำหนักความรู้เดิมของ `Qwen4-35B-A3B`
- **Stage 2 — Conditional DPO / ORPO:** หากผลประเมินหลัง Stage 1 ผ่านด้านอื่นหมดแล้วแต่ยังพบ overthinking loop หรือ failure mode เฉพาะจุด ค่อยรัน preference tuning รอบสั้นโดยใช้ chosen จากครูและ rejected จาก negative traces จริง

### 4.3 Evaluation Suite — 8 เกณฑ์ (`eval/harness_eval.py`, `eval/judge.py`)

เทียบ Base `Qwen4-35B-A3B` vs MinosFT LoRA บนชุดโจทย์จริงชุดเดียวกันภายใต้ Deepseek Harness, OpenCode Browser และ `Strata-xeno` — `eval/judge.py` ตัดสิน 8 เกณฑ์ (งาน lookup/recovery, เลือก tool ตรงครู, ความยาว `<think>`, reasoning, คำถามตรง, schema ของ call, คำตอบถูกตัด/CJK, งานยาก) ซึ่งจัดกลุ่มได้เป็นห้าแกนนี้:

1. **Tool-first & Parallel Batch Rate:** อัตราการเรียก Tool แทนการเดา, ความถูกต้องของ tool schema และสัดส่วนการ batch parallel tool calls
2. **Adaptive Thinking Tier metrics (2026-12-29 policy):** วัด `task_tier` T0–T3 × `effort` envelope/behavior gate — T0/T1 ต้องคิดสั้น/ลงมือเร็วแม้ High/xHigh, T2/T3 คิดละเอียดตามความจำเป็น, forward-only/no restatement-loop, escalation หลัง error และ de-escalation เมื่อกลับ routine; เปรียบเทียบ Base vs v5.2 บน held-out suites ใหม่ภายนอก (ไม่ใช้ collection benchmark logs); รายงาน `effort=unknown` แยก
3. **Recovery Rate:** อัตราการแก้ปัญหาผ่านจริงหลังได้รับ `is_error` / non-zero exit code
4. **CJK Leakage Rate (`cjk_leakage_rate`):** สัดส่วนคำตอบ/thinking ในโจทย์ไทย-อังกฤษที่มีตัวอักษร CJK หลุดปน (เป้าหมาย `0%`)
5. **Pure Reasoning Regression Check:** เทียบคะแนนงาน reasoning ทั่วไปที่ไม่ต้องเรียก Tool เพื่อยืนยันว่าไม่เรียก Tool พร่ำเพรื่อและคุณภาพไม่ตก
6. **Coder behavior targets B26–B43 + frozen raw-selection rubric v1.12 (2026-12-30):** cross-layer contract/access-rule verification, compatibility-preserving schema/API change, calibrated clarification/authority gate, spec-conflict reconciliation, merge integration, evidence-backed design decision note, direct/proportional communication, Thai/i18n correctness, security/safe-boundary handling (conditional/evidence-limited), and change-record/docs/PR hygiene, version-control & GitHub workflow integrity (B36), and PR review/CI/merge-readiness loop (B37), and epistemic calibration/docs-first research-before-acting (B38) with version/citation/stop rules, compaction resilience & long-context discipline (B39), safe bounded execution & host protection (B40), and verification/craft extensions (B4/B6/B20/B23/B10/B15/B19), and production architecture & NFR reasoning under underspecified requirements (B41) with hardware-aware simple design/tradeoff/runbook verification, and relation-aware targeted exploration/pre-edit understanding (B42) with relation map/targeted reads/tradeoffs; define metrics/eval/routing per [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md) and plan §2.1/§6.1; v1.12 additionally adds behavior guardrail extensions `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback` and expands `B22.clean` (no new B target). raw selection applies `coder-behavior-rubric-v1.12-2026-12-30` once (manifest `rubric_version`).

---

## 5. โครงสร้าง Repo

```text
MinosFT/
├── configs/
│   └── filter_rules.yaml                # กฎ denylist/allowlist, กฎคัดเลือก #80 (thinking, taught chars/token, เพดานต่อ session), slice targets, Thai prose & safety
├── scripts/
│   ├── 01_audit_logs.py                 # สแกน read-only ทุกแหล่งที่เปิดใช้ -> docs/audit_report.md
│   ├── 02_redact_normalize.py           # ล้าง secret/path, กรอง CJK/Hangul/Kana + แปลง Qwen4 template (+ clink subagent runs)
│   ├── 03_filter_rebalance.py           # หั่น session, กฎคัดเลือก #80, --examples replacement & train/val split (#40)
│   ├── 04_make_reasoning_anchors.py     # (ไม่ใช้แล้ว) anchor จาก qwen4-self ถูกแทนด้วยคำตอบของ Opus 5.6
│   ├── 05_translate_claude_thinking.py  # export/apply คำแปล Claude Thai <think> (apply ก่อน 03, #78) เป็นอังกฤษกระชับแบบ strict validation
│   ├── ge_batch_runner.py               # multi-slot zero-LLM-token batch collector สำหรับ Gemini Enterprise ผ่าน browse CLI
│   └── bench_runner/                    # interactive pure-claude autonomous runner (`run-interactive.ps1`, `launch-session.ps1`, `watch-session.ps1`, #59)
├── tests/                               # unit tests ครบทั้ง pipeline, training mask/merge, eval และ batch runner (`637 passed, 1 skipped` บน `main` — 2026-12-29)
├── train/
│   ├── run_lora.py / merge_lora_gguf.py # เทรน LoRA/QLoRA + stochastic Q8_0 GGUF merge (#12)
│   ├── chat_mask.py / check_dataset.py  # label mask ของเทิร์นที่สอน + ตัวตรวจชุดข้อมูลก่อนเทรน
│   └── probe_lora.py / setup_vm.sh      # probe บน Colab + ติดตั้ง stack บน VM
├── eval/
│   ├── harness_eval.py                  # ประเมิน 8 เกณฑ์ + diagnostics บน Deepseek Harness / OpenCode Browser (#16)
│   └── judge.py / tasks.py / reasoning.py # ตัวตัดสิน 8 เกณฑ์, ชุดโจทย์ และโจทย์ reasoning
├── docs/
│   ├── audit_report.md                  # สรุปตัวเลขจริงจาก 01_audit_logs.py (privacy-safe)
│   ├── OPEN-WORK-LEDGER.md              # ตารางติดตามงานคงค้างทั้งหมดของโปรเจกต์
│   ├── remote-collection-guide.md       # คู่มือเก็บ log จากเครื่องอื่น
│   ├── agents/                          # workflow, issue tracker, labels, domain, กฎ Colab
│   ├── research/                        # งานวิจัยที่อ้างถึง (references.md)
│   ├── adr/                             # Architecture Decision Records (ดู docs/adr/)
│   ├── reports/                         # รายงานวินิจฉัยโมเดลและผล merge/eval
│   └── superpowers/                     # plans/ + specs/
├── Obsidian-MinosFT/                    # team memory vault (Home.md = ดัชนี)
├── .claude/ .githooks/ .github/         # hooks, pre-push guards, CI (pytest)
├── data/                                # (gitignored ทั้งหมด — ห้าม commit log ดิบ)
├── CLAUDE.md CONTEXT.md PRODUCT.md DESIGN.md UBIQUITOUS_LANGUAGE.md DONE.md
└── README.md
```

---

## 6. สถานะและ Roadmap (อัปเดต 2026-12-29)

- [x] กำหนด 5 Core Goals และ 12 นิสัยเสียของ Open-Weight Model ที่แก้ด้วย Post-Training (`Qwen4-35B-A3B`)
- [x] สร้าง `configs/filter_rules.yaml`, `scripts/01_audit_logs.py`, `scripts/02_redact_normalize.py`, `scripts/03_filter_rebalance.py`, `scripts/05_translate_claude_thinking.py`, `scripts/ge_batch_runner.py` และ `scripts/bench_runner/` (PR `#3`–`#83` merge แล้ว — **`637 passed, 1 skipped`** บน `main` หลัง PR #125)
- [x] ตัด GPT (`codex`, `opencode`, `gpt-*`) 100%, ดัน `Opus 5.6` = `Fable 5.2` (Co-Tier 1 `2.0`, Keep-All), เปิด Thai prose ระดับโมเดล, แก้ `_has_restated_paragraph` สำหรับ `showThinkingSummaries` ยาว, และแก้ `#40` per-prompt cap + split isolation (PR `#58`)
- [x] แปล Claude Thai `<think>` ครบ `2,211/2,211`, เก็บ `Gemini 4 Neon` EN prose v2 (`265` ข้อ), เก็บ `Fable 5.2` High (`42+` งาน), และเขียน `Opus 5.6` Pure Reasoning Anchor ครบ `144/144` ข้อ (0 rejected)
- [x] สร้าง Q4 GGUF Colab probe + stochastic Q8_0 merge (`#12` / PR `#17`) และ 8-criteria eval + `build` tasks (`#16`, `#51`)
- [x] ปิดคิวเก็บ `Opus 5.6` `xHigh` (`u01`–`u20`, `a01`–`a14`, `o06`–`o35`, `c01`–`c30`) และ build `data/processed_r2g_v2` (2026-12-26, `#78`–`#81`: `1,939` examples, `18.6M` tokens)
- [x] สอน `<think>` จาก Claude เท่านั้นและ build `data/processed_r2g_v3` (2026-12-26, `#86`: `1,812` examples, `14.5M` tokens)
- [x] ลบบรรทัดบอกความคืบหน้าของ thinking summary ออกจาก `<think>` และ build `data/processed_r2g_v3_1` (2026-12-26, `#93`: `544` บรรทัดใน `136` เทิร์นที่สอน เหลือ `0`)
- [ ] วัดหน่วยความจำและความเร็วที่ `--max-tokens 32768` (`--max-steps`) บนเครื่องเช่าของ RunPod (developer ย้ายจาก Colab เมื่อ 2026-12-26; ค่าที่วัดได้มีค่าเดียวคือ `29.3 GB` ที่ 16K จึงต้องใช้การ์ด 48 GB ขึ้นไป)
- [x] เก็บรูปที่ `Read` ส่งกลับ, ปิดช่องโหว่ mask path, ไม่สอนเทิร์นที่อ้างข้อความที่ถูกตัด และ build `data/processed_r2g_v4` (2026-12-26, `#98` `#99`: `1,915` examples, `16.4M` tokens, `1,598` รูป)
- [ ] รัน `train/run_lora.py --max-steps 2 --verify-export` บนเครื่องเช่าเพื่อทดสอบตัวโหลด `bnb-4bit` + vision และตัวป้อนรูป (`#100`, ยังไม่เคยรัน)
- [ ] เทรน Round 2g LoRA บนเครื่องเช่า (`data/processed_r2g_v4`, `--max-tokens 32768`) และประเมิน A/B เทียบ Base `Qwen4-35B-A3B` บน `eval/harness_eval.py` (8 เกณฑ์) + Holdout Eval (`01-VOID`, `07-NOCTURNE`, `Bug Hunt Benchmark`)
- [ ] พิจารณา Stage 2 DPO/ORPO เฉพาะกรณีผลประเมินหลัง Round 2g ยังพบ overthinking loop หรือ failure mode เฉพาะจุด
- [x] v5.2 CPU-phase pipeline/curation + benchmark training default (`exclude_benchmark: false`, provenance/CLI opt-out) — PR #122/#124/#125
- [x] Adaptive Thinking Tier Policy canonical (PR #124, `05ba703`) + deterministic Tier/effort/task_family/quota annotator + expanded benchmark inventory (`144` benchmark records on v8_2; +76 Opus 5.6 Frontend/Underspecified/Reasoning) — PR #125 (`9b7d952`)
- [x] Docs sweep 2026-12-29: README/PRODUCT/DONE/plan/ledger/ADR/reports/Obsidian notes aligned to the canonical policy
- [x] เพิ่ม B24 Root-cause & low-churn editing + B25 Hidden bug/task discovery & autonomous extrapolation (2026-12-30) — plan/report/taxonomy/eval spec
- [x] Frontier Coder behavior gap audit + frozen raw-selection rubric v1.11 (2026-12-30) — B26–B43 incl. B36–B37 VCS/GitHub addendum, B38 docs/research addendum, B39–B40 compaction/safety/craft addendum + 13 tags + B41 production-architecture addendum + 4 tags + B42 relation-aware exploration addendum + 4 tags + extension clauses + rejected list in [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md); docs-only audit + public-source verification from existing data/public sources; v1.0–v1.10 superseded before use (never used for selection) — superseded by v1.12 before use.
- [x] Behavior guardrail extensions after Claude-first check + rubric v1.12 (2026-12-30) — read-only Claude scan 899 target sessions; `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback`; expanded `B22.clean`; no new B target; thresholds/rates unmeasured; [Claude evidence](docs/research/2026-12-30-claude-behavior-extension-evidence.md)
- [ ] Manual audit sample + full benchmark/effort inventory audit + apply frozen raw-selection rubric v1.12 once (record `rubric_version`) + B24–B43 hidden-test fixtures/held-out eval suites/leakage audit + final v5.2 dataset build (#119), then one LoRA training + Base-vs-v5.2 eval on new external held-out suites (#120) — compute-gated; existing previews are pre-policy

ดูรายละเอียดการตัดสินใจด้านสถาปัตยกรรมที่ [docs/adr/](docs/adr/), แผนดำเนินงานเต็มที่ [docs/superpowers/plans/](docs/superpowers/plans/) และ [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md) และ [Coder behavior audit & frozen rubric](docs/research/2026-12-30-coder-behavior-target-audit.md)

---

## 7. ความปลอดภัยและข้อควรระวัง

- **ห้าม commit โฟลเดอร์ `data/` หรือไฟล์ `.jsonl` / `.jsonl.zst` / `.db` ดิบขึ้น Git** — session logs อาจมี API key, credential, โค้ด private และ path ของเครื่องส่วนตัว
- **ห้ามรัน benchmark / data-collection session ภายใต้โฟลเดอร์ repo `MinosFT`** — ให้แยกไปไว้โฟลเดอร์ข้างนอกเสมอ เพื่อไม่ให้ `CLAUDE.md` ถูกโหลดเข้าไปใน session (มี guard บังคับอยู่ใน `scripts/bench_runner/run-interactive.ps1`)
- ห้ามใส่ path ส่วนตัวของเครื่องหรือข้อความ log ดิบลงใน `README.md`, `docs/audit_report.md` หรือ ADR/Plan ใดๆ ใน repo
- ก่อนแชร์ dataset หรือ sample ตัวอย่างออกนอกเครื่อง ต้องผ่านขั้น redact และตรวจ diff/output อย่างน้อยหนึ่งรอบเสมอ

---

## โปรเจกต์ที่เกี่ยวข้อง

- [Kyron](https://github.com/Slow-Inc/Kyron)
- [OrionFX](https://github.com/Slow-Inc/OrionFX)
- [Lynos](https://github.com/Slow-Inc/Lynos)
- `Hyperion`
- `Strata-xeno` / `xeno-skills`

> **B43 addendum (2026-12-30, rubric v1.6):** adds **Cross-domain creative synthesis & research-backed design planning** — decompose a broad creative brief (e.g., voxel Japanese garden with pagoda/dragon/trees/clouds/pink petals/villagers) into design questions; record unknown cultural/aesthetic facts in an explicit research queue (no guessing) and research sources; synthesize a design plan/tradeoffs; implement; verify multi-angle visually + console/FPS/interaction. Dataset evidence: closest real L1098 Fable 5.2 `Voxel Pangoda 1`, Fable voxel benchmarks f13/f14/f15/f45, AETHER L1202; exact prompt absent; search often 0; 8–12 thin-supply; tags `B43.decompose/unknowns/research/plan/verify`. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

> **Knowledge-asymmetry addendum (2026-12-30, rubric v1.7):** Frontier (Fable 5.2/Opus 5.6) has large parametric knowledge and can sometimes solve without search; **Qwen4-35B-A3B has limited active params (~3B)** and must compensate for ignorance with real retrieved data from **all sources** (web search, repo docs/source/tests, official/package docs, reference images, local files, tool experiments, memory/handoff). **Do not imitate frontier no-search on unknown-dependent facts**; no-search frontier voxel logs are design/planning/visual-verification examples only, not research positives for Qwen. Research positives require actual research actions/verified citations; hidden eval includes knowledge-unknown tasks with search tools; routine/known tasks stay direct (no over-search); thin research-positive supply documented, never synthetic retrieval. v1.7 supersedes v1.6 (v1.0–v1.6 never used). See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Strategic direction addendum (2026-12-30, rubric v1.8):** Coding does not always need huge parameter counts; **raw capability + work discipline + high-efficiency workflow** are primary. Moderate core knowledge (algorithms/logic/software engineering concepts) suffices; out-of-weight knowledge is compensated by **search/retrieval from all sources**. v1.7's “limited active params ⇒ search” must not mean search replaces capability/workflow: do not over-search known/core coding tasks, under-search unknown facts, use search as a crutch for weak coding/planning/verification, or pursue encyclopedic knowledge. Eval adds held-out raw-capability (algorithm/logic/coding) + workflow efficiency + closed-book reasoning/knowledge guardrail (GPQA is Google-proof scientific reasoning, not retrieval) + search-enabled knowledge-unknown tasks. v1.8 supersedes v1.7 (v1.0–v1.7 never used); active B1–B43 unchanged. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Creative search-depth addendum (2026-12-30, rubric v1.9):** In creative/3D/voxel work, search is allowed and **should** be used: Qwen4-35B weight knowledge may give coarse landmark/general facts but not fine detail/form/setting; extrapolate from the prompt how much/what to search; identify subject/landmark; search fine detail + setting/context beyond weights; curate coherent complementary iconic elements (torii/lake/mountain/Japanese weather/temples/gassho-zukuri/ryokan/tea house/Japanese house/bonsai) matched to subject — not random clutter; adaptive search budget (not none/endless); cite/verify. B43 adds `B43.identify`/`scope`/`detail`/`curate`; no-search frontier voxel logs remain plan/visual-verify only, not research positives; B43 8–12 thin-supply; v1.9 supersedes v1.8 (v1.0–v1.8 never used). See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Visual-reference grounding addendum (2026-12-30, rubric v1.10):** Frontier creative/3D detail comes from fine detail in weights; Qwen4-35B often renders bare shapes (rough shape known, detail missing), while its strong pure reasoning can exploit real references. Creative/3D/voxel search must include **real visual references** (images/photos/assets — not text only), actually view/analyze them (image search/read_image/browser/contact sheets), extract detail (silhouette/proportion/ornament/surface texture/material/color/lighting/context), transfer into voxel/3D under budget, compare render-vs-reference and iterate; cite/license; no fabricated refs. B43 adds `B43.visual_refs`/`B43.surface_detail`; no-search frontier voxel logs are not visual-research positives; v1.10 supersedes v1.9 (v1.0–v1.9 never used); B43 8–12 thin-supply. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Behavior-bottleneck benchmark evidence addendum (2026-12-30, rubric v1.11):** Verified public profile — DeepSWE `61.8`/NL2Repo `51.7`; SWE-rebench `29.7%` resolved (pass@3 `49.0%`, `29.9M` tokens/problem); FrontierCode `16.1%`; Terminal-Bench `21.2` vendor / `21.7` AA; LiveBench 2.0 Agentic `24.7`, Coding `53.1`, Reasoning `75.8`, Research `77.5`; AA `278k` output tokens and `49.6` min/task at xhigh — supports **behavior-first focus** because behavior/long-horizon execution is the main bottleneck in the available data. GPQA is a closed-book scientific-reasoning guardrail (Google-proof, not retrieval); LiveBench Coding `77.8` and supplied AIME/Furniture Assembly/Physical Engineering's Last Exam/FrontierMath/CritPt/Mystery/Chess figures are unverified/not used; raw-capability/architecture ceiling remains. No new target (B1–B43); v1.11 supersedes v1.10 (v1.0–v1.10 never used). See [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md) and [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Behavior guardrail extensions addendum (2026-12-30, rubric v1.12):** After a Claude-first check of 899 target sessions (Opus 5.5 514, Opus 5.6 329, Fable 5.2 56) plus existing audits, Claude has partial-to-strong evidence for all four developer-proposed habits, but coverage is uneven. Workspace hygiene is already covered by `B22.clean` (+ `B36`/`B14`/`B40`), so v1.12 expands `B22.clean` instead of duplicating `B36.hygiene`; stop-loss overlaps `B4.failfast`/`B17`/`B28.risk_stop`, test integrity/minimal diff overlaps `B16.redgreen`/`B20.oracle`/`B24.delta`/`B10.yagni`, and evidence pushback overlaps `B7.retract`/`B29`/`B32`. v1.12 adds extension tags `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback` under existing B targets; no new B number (B1–B43 unchanged); v1.12 supersedes v1.11 (v1.0–v1.11 never used). Caveats: the exact 2–3-hypothesis threshold and test-weakening/incidental-edit/false-premise rates are unmeasured; user-premise pushback evidence is thin (L1179); baseline/eval TBD Phase 5. See [Claude behavior-extension evidence](docs/research/2026-12-30-claude-behavior-extension-evidence.md) and [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
