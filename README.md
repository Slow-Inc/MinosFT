# MinosFT

LoRA SFT / Post-Training (และ conditional Stage 2 DPO/ORPO) pipeline สำหรับ**ดัน `Qwen4-35B-A3B` ไปให้สุดเพดานความรู้ที่มันมีอยู่แล้วจาก Pre-Training** ด้วยการ**ปรับพฤติกรรมและนิสัยการทำงานใหม่ (Behavior & Policy Post-Training)** ไม่ใช่การยัดความรู้ใหม่ — เพื่อ**นำอาการคิดวนในหัวและ AI-slop ของตระกูล Qwen ออก**, ถ่ายทอด **Taste การออกแบบ Frontend / 3D / Library และวินัยการทำงานแบบ Claude (`Opus 5.6` + `Fable 5.2` Co-Tier 1 Keep-All + `Opus 5.5`)**, ใช้ **ภาษาไทย/อังกฤษที่เคลียร์และเป็นธรรมชาติแบบ `Fable 5.2 + Opus 5.6 + Gemini 4`**, ปลอด CJK leakage และไม่ทำให้ความสามารถ reasoning เดิมเสื่อม

> **ปรัชญาหลัก (Core Mission):** `Qwen4-35B-A3B` มีความรู้และความฉลาดพื้นฐานสูงอยู่แล้ว (`56.8B` gross = `35B` MoE + `20B` Engram + `2B` MTP, `3B` active, 1M context, VL) แต่คอขวดคือ *นิสัยตอนทำงานจริง* (คิดวน 60k–137k chars, ไม่ออกแรงตรวจงาน, Landing Page ติด AI-slop, ปั้น 3D ลอย) ถึงจะมีเพดานของพารามิเตอร์ แต่เป้าหมายของ MinosFT คือ**ปลดล็อกและดันศักยภาพแฝงจาก Pre-Training ออกมาให้สุดด้วย Post-Training ที่สะอาดและแม่นยำ**

> **ที่มาของชื่อ:** อ้างอิงจาก **Minos** ในตำนานกรีก (ผู้พิพากษาชี้ขาดและเจ้าแห่งเขาวงกต) สะท้อนเป้าหมายสองอย่างของโปรเจกต์คือ *ตัดสินผลจากหลักฐานจริงที่ Tool คืนกลับมา* และ *พาโมเดลออกจากเขาวงกตของการคิดวน*

---

## 1. เป้าหมายหลัก 5 ข้อ (5 Core Goals)

โมเดลสาย reasoning มักเสีย token ไปกับการเดาไฟล์ จำลอง output ของคำสั่ง คิดวนใน `<think>` แม้กับคำถามง่ายๆ หรือหลุดตัวอักษรจีนปนในข้อความไทย/อังกฤษ MinosFT จึงวางเป้าหมายหลัก 5 ข้อที่ต้องผ่านพร้อมกัน:

1. **Tool-first, Iterative & Design Taste แบบ Claude (`Fable 5.2` + `Opus 5.6`)**
   - เรียก Tool เพื่ออ่านไฟล์/รันคำสั่งและสังเกตผลจริงแบบ `write -> observe -> edit -> verify` และ**นำนิสัยการคิดวน/ทดในหัวของตระกูล Qwen ออก**
   - ถ่ายทอด **Taste การออกแบบ (Architecture, UI, Edge-case & Testing discipline)** จาก **Claude โดยเฉพาะ `Fable 5.2` และ `Opus 5.6`** พร้อมยิง **parallel tool calls** เมื่อคำสั่งอิสระต่อกันเพื่อลดจำนวนรอบและ latency
2. **Adaptive Reasoning (3 ระดับ — แบ่งบทบาทตามจุดแข็งครูแต่ละรุ่น, ไม่ตัด `<think>` ทิ้งดื้อๆ)**
   - **Tier 1 — Trivial prompts** (เช่น `"สวัสดี"`, ถามตอบสั้นๆ): `<think>` ว่าง หรือ `< 50` chars ตอบทันทีไม่ overthink — ครูหลัก: `Gemini 4 Neon / Carbon` (trivial)
   - **Tier 2 — Routine tool calls & Error Recovery** (งานประจำวัน): `<think>` กระชับประมาณ `100–600` chars ระบุเหตุผลและเรียก Tool / แก้ Error เลย — ครูหลัก: **`Opus 5.6`** (เร็ว คม `med 137c`, parallel `34.2%`, `0` read-only bloat) + **`Opus 5.5`** (Error Recovery แน่น) + turn ดีบักของ `Fable 5.2`
   - **Tier 3A — Frontend Design, 3D Interactive, Creative Libraries & CoT Self-Briefing (งานสร้างสรรค์/UI):** อนุญาตให้คิดออกแบบละเอียดแบบ progressive และคิดต่อยอดเองจาก prompt สั้น — ครูหลัก: **`Opus 5.6`** (`High` / **`xHigh`**, Co-Tier 1 `2.0`, Keep-All)
   - **Tier 3B — Backend, Systems, Algorithms & Deep Architecture (งานระบบ/สถาปัตยกรรมยาก):** อนุญาตให้คิดละเอียดแบบ **progressive** ได้เต็มที่ (`max_thinking_chars: null` ไม่มี flat cap) โดยไม่วนลังเล — ครูหลัก: **`Fable 5.2`** (`High`, Co-Tier 1 `2.0`, Keep-All, `self_check 0.11/1k`) + `Gemini 4 Neon / Carbon` (progressive planning)
3. **Error Recovery**
   - เมื่อเจอ `is_error` หรือ command failure โมเดลต้องอ่าน error จริงจาก Tool output แล้วแก้จุดผิดพลาดจนผ่าน แทนการเดาซ้ำหรือเรียกคำสั่งเดิมวน
4. **Zero CJK Leakage & Natural Thai Prose**
   - ข้อความตอบกลับและ `<think>` ในงานภาษาไทยและภาษาอังกฤษต้องไม่มีตัวอักษรจีน/เกาหลี/ญี่ปุ่น (CJK + Hangul + Kana) หลุดปนเข้ามา
   - **นโยบายแหล่งภาษา (Prose Source Policy — ไทย + อังกฤษ):** จัดลำดับคุณภาพภาษาเป็น **Tier 1 (อันดับ 1 — เหนือกว่า Gemini 4):** **`Fable 5.2`** (ตอบเคลียร์ ตรงประเด็น ไม่ติดอวยและไม่แข็ง) → **Tier 2 (เทียบเท่ากัน):** **`Opus 5.6`** ≈ **`Gemini 4 Neon` / `Gemini 4 Carbon`** *(Carbon เฉพาะ prose/trivial; Carbon thinking สงวนไว้สำหรับ complex planning เท่านั้น)* → **Tier 3:** `Gemini 4 Helium` > `Hydrogen` และยังคงคัด Thai prose จาก `Opus 5.5`, `Sonnet 5.6`, Claude รุ่นเก่าออก (ส่วน `<think>` ภาษาไทยของ Claude รุ่นเดิมถูกแปลเป็นอังกฤษกระชับด้วย `scripts/05_translate_claude_thinking.py`)
5. **No Regression on Base Reasoning**
   - คงความสามารถ reasoning พื้นฐานของ `Qwen4-35B-A3B` ด้วย **conservative LoRA** + **Pure Reasoning Anchor (`144` ข้อที่ `Opus 5.6` เขียนใหม่แทน `qwen4-self`)** + **Stochastic Q8_0 GGUF merge**

---

## 2. เป้าหมายและสภาพแวดล้อม

| รายการ | รายละเอียด |
| :--- | :--- |
| **Base model** | `Qwen4-35B-A3B` (`56.8B` gross = `35B` MoE + `20B` Engram + `2B` MTP, `3B` active, native 1M context, VL · DeepSWE v1.1 `61.8`, GPQA `~86.9%`, WebDev Arena `~1565 Elo`) |
| **Teacher sources** | 3 แหล่งหลัก (**Claude + Gemini 4 ล้วน 100%**): `claude` (**`Opus 5.6` = `Fable 5.2` Co-Tier 1 `2.0` Keep-All**, `Opus 5.5` Keep-All, `Sonnet 5.6`), `antigravity` (Gemini 4), `gemini_enterprise` (Gemini 4 Neon/Carbon) *(ตัด `codex`/`opencode` GPT ออกแล้วใน PR `#58`)* |
| **Training method** | Stage 1: Conservative LoRA/QLoRA SFT (`Round 2g`) -> Conditional Stage 2: DPO/ORPO เฉพาะกรณี eval พบ loop คงเหลือ |
| **Target harnesses** | Deepseek Harness, OpenCode Browser, `Strata-xeno`, `xeno-skills` |
| **Local hardware** | Intel Core i5-13500, RTX 4070 Super 12GB + RTX 5060 Ti 16GB (VRAM รวม 28GB), DDR5 48GB (และ Colab A100 สำหรับรันเทรน) |

---

## 3. ชุดข้อมูลเทรนและสถานะการเก็บข้อมูล (อัปเดต 2026-12-26)

**ชุดปัจจุบัน: `data/processed_r2g_v2` (สร้าง 2026-12-26, #78–#81)** — `1,939` examples (`1,698` train / `241` val), `18.6M` tokens, `5,070` เทิร์นที่สอน (`3,974` มี `<think>`), `off_share: 0.024` ตัวอย่างที่ใช้ tool (`tool` / `recovery` / `planning`) ต้องมี `<think>`, สอนอย่างน้อย `0.3` ตัวอักษรต่อ token และไม่เกิน `10` ตัวอย่างต่อ session (ทุกโมเดล) session ใหญ่สุดกิน `1.6%` ของ tokens สัดส่วน tokens ตามที่มา: งานจริงบน Antigravity `22.1%`, Underspecified `19.1%`, งานจริงของ Claude `16.0%`, Frontend `13.2%`, Awwwards `11.6%`, Fable benchmark `9.9%`, SWE-Bench-Real `3.6%`, Creativity `1.1%`, คำตอบสั้น/ภาษา `3.2%` ก่อนเทรนต้องวัดหน่วยความจำและความเร็วที่ `--max-tokens 32768` บน A100 ก่อน (ดู `docs/OPEN-WORK-LEDGER.md`) รายละเอียดการ build อยู่ใน `DONE.md` ข้อความด้านล่างของหัวข้อนี้เป็นสถานะก่อน rebuild เก็บไว้อ้างอิง

ชุดข้อมูลพร้อมเทรนบนดิสก์รุ่นก่อน rebuild (`data/processed_r2g`, สร้างเมื่อ 2026-12-24) มี `1,536` examples (`8.68M` tokens, `off_share: 0.30`) — **กำลังจะ rebuild เป็นชุด `Round 2g (v2)` บนกฎล่าสุดของ `main` (`e50e4f4`: ตัด GPT 100%, ตัด `qwen4-self` 100%, แยก split ตาม prompt `#40`, และ Keep-All `Fable 5.2` + `Opus 5.6`)** โดยใช้ของใหม่ที่เก็บเสร็จแล้วและกำลังเก็บอยู่ดังนี้:

| แหล่งข้อมูลใหม่สำหรับ Rebuild `Round 2g` | สถานะ (2026-12-25) | บทบาทในชุดเทรน |
| :--- | :--- | :--- |
| **Claude Thai `<think>` Translation (`05_translate_claude_thinking.py`)** | ✅ เสร็จ (`2,211/2,211`, 0 skipped) | กู้ `<think>` ของ Claude ที่เดิมเป็นไทยให้เป็นอังกฤษกระชับ |
| **`Gemini 4 Neon` English Prose v2 (`ge_batch_runner.py`)** | ✅ เสร็จ (`265` ข้อ, คละ `xs/s/m/l`, 0 fixed labels) | ร้อยแก้วอังกฤษธรรมชาติ (แทน v1) |
| **`Fable 5.2` High Benchmark (`f01`–`f52` + `Voxel Pangoda 1`)** | ✅ เสร็จ (`42+` งาน, `704+` `<think>` turns) | Backend, Systems, Algorithms, Physics/Voxel 3D + ภาษา #1 |
| **`Opus 5.6` Pure Reasoning Anchor (`r01`–`r12`)** | ✅ เสร็จ (`144/144` ผ่าน `verify_opus56.py`, 0 rejected) | แทนที่ `qwen4-self` ทั้งก้อน กัน regression โดยไม่ติดสไตล์ตำรา |
| **`Opus 5.6` `xHigh` One-Liner CoT (`u01`–`u20`)** | 🟡 กำลังรันอัตโนมัติ (`u01` เสร็จแล้ว, `Concurrency=4`) | สอนคิดต่อยอดเอง (Self-Briefing CoT) จาก prompt สั้น 1 ประโยค |
| **`Opus 5.6` `xHigh` Awwwards & Library Mastery (`a01`–`a14`)** | 🟡 อยู่ในคิวอัตโนมัติ | `GSAP`, `Matter.js`, `Framer Motion`, `Radix`, `TanStack`, `React Flow`, `R3F Postprocessing`, `Zod`, `PixiJS` |
| **`Opus 5.6` `xHigh` Frontend + 3D Modeling (`o01`–`o35`)** | 🟡 เสร็จ `5/35` (`o01`–`o05`), เหลือ `o06`–`o35` ในคิว | 7 แนวดีไซน์ Modern UI + Procedural 3D (ห้ามปั้นลอย, ตรวจ 4 มุม) |
| **`Opus 5.6` / `Fable 5.2` Non-Coding Creativity (`c01`–`c30`)** | 🟡 อยู่ในคิวอัตโนมัติ (`15` TH + `15` EN) | Brainstorming, Product Ideation, Copywriting, Storytelling ไร้ cliché |
| **Holdout Eval (ห้ามใส่เข้า Train)** | 🔒 กันแยกไว้ | `ohmiler/01-VOID` & `07-NOCTURNE`, `Bug Hunt Benchmark`, `eval/harness_eval.py` (8 เกณฑ์) |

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

| Source | Tokens | สัดส่วน | บทบาทในชุดเทรน |
| :--- | ---: | ---: | :--- |
| `claude` | 5,226,247 | 60.2% | Tool execution, Error Recovery, Multi-step `edit->verify` + `1,302` English `<think>` turns (`759` แปลจากไทยด้วย `05_translate_claude_thinking.py`, `543` เป็นภาษาอังกฤษเดิมของ Claude) |
| `antigravity` | 2,582,290 | 29.7% | Gemini 4 (`Neon = Argon > Helium > Hydrogen`) parallel tool batching, progressive thinking และภาษาไทยธรรมชาติ |
| `codex` | 573,421 | 6.6% | GPT-5.6/6 CLI & exec trajectories |
| `gemini_enterprise` | 172,327 | 2.0% | `Gemini Neon` / `Carbon` curated Thai prose, trivial calibration, progressive planning และ thinking backfill |
| `qwen4-self` | 64,981 | 0.7% | Pure Reasoning Anchor กัน regression |
| `opencode` | 62,387 | 0.7% | GPT-5.6-sol / luna tool trajectories |

**ผลตรวจความสะอาด (Audit Gates — PASS ทุกข้อ):** `CJK / Hangul / Kana = 0`, `Thai ใน <think> = 0`, `non-Gemini Thai prose = 0`, `flattery = 0`, `examples_input.invalid = 0`

*(สำหรับผลสแกน log ดิบตั้งต้นจาก `scripts/01_audit_logs.py` — `1,409` ไฟล์, `4,493.84 MB`, `76,584` tool calls — ดูรายละเอียดใน [docs/audit_report.md](docs/audit_report.md))*

### นโยบายการคัดออก (Explicit Exclusions ใน `configs/filter_rules.yaml`)

- **Global model denylist (ห้ามใช้เป็น teacher เด็ดขาด):** `DeepSeek` (`deepseek*`), `GLM` (`glm*`, `*glm*`), `Qwen3.8` (`qwen3.8*`, `qwen38*`), **`GPT` (`gpt-*` — ตัด `codex` และ `opencode` ออกทั้งหมด ณ 2026-12-25 เพื่อให้นิสัยการคิดและการเรียก Tool เป็นเนื้อเดียวกัน 100% เฉพาะ Claude + Gemini 4 ล้วน)**, โมเดลฟรี/ทดลอง (`space-bunny*`, `muse-spark*`, `kimi*`), โมเดล Gemini ต่ำกว่า 4 (`gemini-1*`, `gemini-2*`, `gemini-3*`), `<synthetic>` และ `<unknown>` — ยกเว้น Gemini ต่ำกว่า 4 ที่ใช้ได้**เฉพาะการเทรนภาษา** (ดู [ADR 0002](docs/adr/0002-pre4-gemini-language-only.md))
- **`gemini_cli` ถูกปิดใช้งาน (`enabled: false`):** ไฟล์ทั้งหมด `5,102` ไฟล์ในแหล่งดังกล่าวเป็น metadata ของ `a2a-serv` โดยมี `0` chat sessions
- **นโยบายภาษา (Prose Source Policy ใน `configs/filter_rules.yaml`):** ลำดับความสำคัญภาษาคือ **Tier 1: `Fable 5.2`** > **Tier 2: `Opus 5.6` ≈ `Gemini 4 Neon/Carbon`** > **Tier 3: `Helium > Hydrogen`**; ยังคงตัด Thai prose จาก `Opus 5.5`, `Sonnet 5.6`, Claude รุ่นเก่า, `codex`, `opencode` ออก และแปล `<think>` ภาษาไทยของ Claude เป็นอังกฤษกระชับด้วย `scripts/05_translate_claude_thinking.py`
- **Domain Rebalance (ฝั่ง `claude`):** ลดน้ำหนักโปรเจกต์สาย C++/CUDA research (`mip-research`, `Dynamic-KVCache` ที่กินพื้นที่ 81.0% ของ bytes ดิบ) เหลือ `0.45` และเพิ่มน้ำหนักให้ `OrionFX`, `Lynos`, `Agentic-Management` และ `xeno-skills`

---

## 4. Pipeline การเตรียมข้อมูล, การเทรน และการวัดผล

### 4.1 Data Pipeline & 6-Slice Data Mix

1. **Audit (`scripts/01_audit_logs.py`) — เสร็จแล้ว**
   สตรีมสแกน read-only ทั้ง 4 แหล่ง แยก allowed/excluded models, ตรวจคุณภาพ `<think>` (progressive vs redundant loop), นับ redundant tool calls, `tool_result > 20k`, base64, compact markers และ `mcp__*` tools โดยไม่หลุด local path หรือเนื้อหา log ดิบลงรายงาน
2. **Sanitize, CJK-Leakage Filter & Normalize (`scripts/02_redact_normalize.py`)**
   - ตัด `progress` / `file-history-snapshot` / `api-request-blob` / base64 image ทิ้ง
   - ล้าง secret, API key, token และ normalize local path เฉพาะเครื่องให้เป็น path กลาง
   - **CJK-leakage filter:** ตรวจจับเทิร์นที่มีตัวอักษรจีน/เกาหลี/ญี่ปุ่นหลุดปนในคำตอบภาษาไทย/อังกฤษ แล้วเก็บไว้เป็นบริบทโดยไม่สอน (#74) พร้อมเปิดรับ Thai prose ระดับโมเดลเฉพาะ `claude-fable-*` และ `claude-opus-5-6*`
   - แปลงเข้า chat template และ tool-call format ของ `Qwen4-35B-A3B`
3. **Segment, Truncate, Filter & 6-Slice Rebalance (`scripts/03_filter_rebalance.py`)**
   - หั่น long session ตาม compact/task boundary, จำกัด `max_tokens: 32,768`, ตัวอย่างที่ใช้ tool ต้องมี `<think>` + `min_taught_chars_per_token: 0.3` + `max_examples_per_session: 10` (`#80`), `max_examples_per_prompt: 5` สำหรับตัวอย่างที่ไม่ใช้ tool (พร้อมแยก split ด้วย union-find ไม่ให้ prompt ซ้ำหลุดทั้ง train/val, `#40`), และ truncate `tool_result` ที่เกิน `20,000` chars โดยเก็บหัว (`8k`), ท้าย (`8k`) และบรรทัด error สำคัญ
   - ประกอบชุดเทรนแบบ **6-Slice Balanced Data Mix** พร้อม multi-step weighting (`edit->verify 4.0x`, `error->fix->verify 6.0x`, `3+ steps 2.0x`) และ `max_single_step_share: 0.25`:
     1. **`tool` (`45%`):** Tool-first, Frontend/3D/Libraries & Parallel Batching trajectories
     2. **`recovery` (`25%`):** Error Recovery trajectories (`is_error -> observe -> fix -> verify`)
     3. **`planning` (`15%`):** Complex Progressive Planning & CoT Self-Briefing trajectories
     4. **`reasoning` (`5%`):** Pure Reasoning Anchor (`144` ข้อจาก `Opus 5.6` แทน `qwen4-self`) กัน regression
     5. **`trivial` (`5%` / `min 300 ex`):** Trivial-prompt Calibration (`<think>` ว่างหรือสั้นมาก)
     6. **`language` (`5%` / `min 300 ex`):** Natural Thai/English prose จาก `Fable 5.2`, `Opus 5.6` และ `Gemini 4` (`v2` EN + TH)
   - รองรับ `--examples` (กรอง source ที่ปิด/denylist อัตโนมัติ) พร้อมแยก `train` / `val` ทั้งระดับ session และ opening prompt

### 4.2 Two-Stage Training Strategy

- **Stage 1 — Conservative LoRA / QLoRA SFT (`train/run_lora.py`):** เทรน LoRA adapter บน 6-Slice Data Mix ด้วย rank และ learning rate แบบ conservative เพื่อปลดล็อกพฤติกรรม Tool-first / Adaptive Reasoning / Frontend Taste โดยไม่ทำลายน้ำหนักความรู้เดิมของ `Qwen4-35B-A3B`
- **Stage 2 — Conditional DPO / ORPO:** หากผลประเมินหลัง Stage 1 ผ่านด้านอื่นหมดแล้วแต่ยังพบ overthinking loop หรือ failure mode เฉพาะจุด ค่อยรัน preference tuning รอบสั้นโดยใช้ chosen จากครูและ rejected จาก negative traces จริง

### 4.3 5-Axis Evaluation Suite (`eval/harness_eval.py`)

เทียบ Base `Qwen4-35B-A3B` vs MinosFT LoRA บนชุดโจทย์จริงชุดเดียวกันภายใต้ Deepseek Harness, OpenCode Browser และ `Strata-xeno`:

1. **Tool-first & Parallel Batch Rate:** อัตราการเรียก Tool แทนการเดา, ความถูกต้องของ tool schema และสัดส่วนการ batch parallel tool calls
2. **Adaptive Reasoning 3-Tier Calibration:** วัดความยาว `<think>` แยก 3 ระดับ — รวมถึง **Trivial-prompt test** (เช่น `"สวัสดี"` ต้องใช้ `<think>` ว่างหรือ `< 50` chars), routine tool calls (`100–600` chars) และ complex planning (zero redundant loop)
3. **Recovery Rate:** อัตราการแก้ปัญหาผ่านจริงหลังได้รับ `is_error` / non-zero exit code
4. **CJK Leakage Rate (`cjk_leakage_rate`):** สัดส่วนคำตอบ/thinking ในโจทย์ไทย-อังกฤษที่มีตัวอักษร CJK หลุดปน (เป้าหมาย `0%`)
5. **Pure Reasoning Regression Check:** เทียบคะแนนงาน reasoning ทั่วไปที่ไม่ต้องเรียก Tool เพื่อยืนยันว่าไม่เรียก Tool พร่ำเพรื่อและคุณภาพไม่ตก

---

## 5. โครงสร้าง Repo

```text
MinosFT/
├── configs/
│   └── filter_rules.yaml                # กฎ denylist/allowlist, slice targets, multi-step boosts, single-step cap, Thai prose & safety
├── scripts/
│   ├── 01_audit_logs.py                 # สแกน read-only 4 แหล่ง -> docs/audit_report.md
│   ├── 02_redact_normalize.py           # ล้าง secret/path, กรอง CJK/Hangul/Kana + แปลง Qwen4 template (+ clink subagent runs)
│   ├── 03_filter_rebalance.py           # หั่น session, truncate 20k, multi-step/verify boost, --examples replacement & train/val split (#40)
│   ├── 05_translate_claude_thinking.py  # export/apply คำแปล Claude Thai <think> (apply ก่อน 03, #78) เป็นอังกฤษกระชับแบบ strict validation
│   ├── ge_batch_runner.py               # multi-slot zero-LLM-token batch collector สำหรับ Gemini Enterprise ผ่าน browse CLI
│   └── bench_runner/                    # interactive pure-claude autonomous runner (`run-interactive.ps1`, `launch-session.ps1`, `watch-session.ps1`, #59)
├── tests/                               # unit tests ครบทั้ง pipeline, training mask/merge, eval และ batch runner (`362 passed, 1 skipped` บน `main`)
├── train/
│   ├── run_lora.py / merge_lora_gguf.py # เทรน LoRA/QLoRA + stochastic Q8_0 GGUF merge (#12)
│   └── ...
├── eval/
│   └── harness_eval.py                  # ประเมิน 8 เกณฑ์ + diagnostics บน Deepseek Harness / OpenCode Browser (#16)
├── docs/
│   ├── audit_report.md                  # สรุปตัวเลขจริงจาก 01_audit_logs.py (privacy-safe)
│   ├── OPEN-WORK-LEDGER.md              # ตารางติดตามงานคงค้างทั้งหมดของโปรเจกต์
│   ├── adr/                             # Architecture Decision Records (ดู docs/adr/)
│   ├── reports/                         # รายงานวินิจฉัยโมเดลและผล merge/eval
│   └── superpowers/plans/               # แผนงานหลักและแผนย่อย (ดู docs/superpowers/plans/)
├── data/                                # (gitignored ทั้งหมด — ห้าม commit log ดิบ)
└── README.md
```

---

## 6. สถานะและ Roadmap (อัปเดต 2026-12-25)

- [x] กำหนด 5 Core Goals และ 12 นิสัยเสียของ Open-Weight Model ที่แก้ด้วย Post-Training (`Qwen4-35B-A3B`)
- [x] สร้าง `configs/filter_rules.yaml`, `scripts/01_audit_logs.py`, `scripts/02_redact_normalize.py`, `scripts/03_filter_rebalance.py`, `scripts/05_translate_claude_thinking.py`, `scripts/ge_batch_runner.py` และ `scripts/bench_runner/` (PR `#3`–`#60`, **`362 passed, 1 skipped`** บน `main`)
- [x] ตัด GPT (`codex`, `opencode`, `gpt-*`) 100%, ดัน `Opus 5.6` = `Fable 5.2` (Co-Tier 1 `2.0`, Keep-All), เปิด Thai prose ระดับโมเดล, แก้ `_has_restated_paragraph` สำหรับ `showThinkingSummaries` ยาว, และแก้ `#40` per-prompt cap + split isolation (PR `#58`)
- [x] แปล Claude Thai `<think>` ครบ `2,211/2,211`, เก็บ `Gemini 4 Neon` EN prose v2 (`265` ข้อ), เก็บ `Fable 5.2` High (`42+` งาน), และเขียน `Opus 5.6` Pure Reasoning Anchor ครบ `144/144` ข้อ (0 rejected)
- [x] สร้าง Q4 GGUF Colab probe + stochastic Q8_0 merge (`#12` / PR `#17`) และ 8-criteria eval + `build` tasks (`#16`, `#51`)
- [ ] ปิดคิวเก็บ `Opus 5.6` `xHigh` (`u01`–`u20`, `a01`–`a14`, `o06`–`o35`, `c01`–`c30`) แล้ว rebuild `data/processed_r2g` รอบสุดท้ายจาก `main`
- [ ] เทรน Round 2g LoRA บน Colab A100 และประเมิน A/B เทียบ Base `Qwen4-35B-A3B` บน `eval/harness_eval.py` (8 เกณฑ์) + Holdout Eval (`01-VOID`, `07-NOCTURNE`, `Bug Hunt Benchmark`)
- [ ] พิจารณา Stage 2 DPO/ORPO เฉพาะกรณีผลประเมินหลัง Round 2g ยังพบ overthinking loop หรือ failure mode เฉพาะจุด

ดูรายละเอียดการตัดสินใจด้านสถาปัตยกรรมที่ [docs/adr/](docs/adr/) และแผนดำเนินงานเต็มที่ [docs/superpowers/plans/](docs/superpowers/plans/)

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
