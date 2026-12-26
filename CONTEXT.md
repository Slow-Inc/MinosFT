<!-- lang:en -->
# MinosFT System Context

## Language

> **Canonical glossary = `UBIQUITOUS_LANGUAGE.md`** (root). The terms below are a
> local quick-reference for this document; if they ever disagree, `UBIQUITOUS_LANGUAGE.md` wins.

**Tool-first**:
Target behavior where `Qwen4-35B-A3B` invokes a tool to inspect files or execute commands and checks real environment feedback instead of guessing or simulating command output inside `<think>`.
_Avoid_: tool-spam, blind tool calling, no-think mode

**Recovery trajectory**:
A logged sequence where a tool returns `is_error`, the model reads the actual error output, edits/retries, and verifies success (`call -> observe -> fix -> verify`).
_Avoid_: happy-path-only sample, error log dump

**Teacher logs**:
Raw session logs of the teachers that serve as the distillation source for MinosFT: Claude Code sessions (Fable 5.2, Opus 5.6, Opus 5.5) under `C:\Users\xenod\.claude\projects`, Antigravity sessions (Gemini 4) under `~/.gemini/antigravity/brain`, plus generated Gemini Enterprise prose.
_Avoid_: synthetic transcripts, scraped chat dumps

### Example dialogue

> **Dev A:** "Let's strip all `<think>` blocks from the teacher logs so the model stops looping."
> **Dev B:** "No — naive `<think>` stripping hurts reasoning quality. We keep reasoning intact and train **Tool-first** behavior and **Recovery trajectories** via LoRA SFT."

---

## Current state — 2026-12-26

The two sections below were written on 2026-12-22, before the pipeline was built. They stay as the design record. What differs today:

- **Teacher logs** are Claude Code sessions (Fable 5.2, Opus 5.6, Opus 5.5, some Sonnet), Antigravity sessions (Gemini 4, all of them real work) and generated Gemini Enterprise prose. GPT sources (`codex`, `opencode`) are disabled.
- **Thinking is taught from Claude only (#86, developer 2026-12-26).** `examples.thinking_models` is `claude-*`. Gemini 4 is language data: a prose answer without tools is taught without its thinking, and its tool-use examples are left out of the set. The stored English translations of the Thai thinking of Opus 5.5 / Sonnet were written by Gemini Neon; the developer confirmed on 2026-12-26 that they stay, because the reasoning in them is Claude's.
- **The pipeline is built** and runs as `01_audit_logs` → `02_redact_normalize` → `05_translate_claude_thinking apply` → `03_filter_rebalance`. `apply` swaps the Thai thinking of Opus 5.5 / Sonnet for its stored English translation; Thai thinking of Fable 5.2 and Opus 5.6 is taught as written. In `03`, a Claude turn that calls an `mcp__*` tool is kept as context and never taught (#68); calls of `mcp__claude-artifacts__*` are removed.
- **Selection (#80):** a tool-use example (slices `tool`, `recovery`, `planning`) is kept only if it has thinking, teaches at least 0.3 characters per token, and is among the 10 of its session that teach most for their size. This holds for every model. Project weights and multi-step boosts now decide the order of candidates, not the proportions.
- **Output:** `data/processed_r2g_v4/` (1,915 examples, 16.4M tokens, built 2026-12-26 with #98 and #99): 4,199 taught turns, 2,989 with thinking, all of them written by Claude; 1,101 Gemini prose examples without thinking. It is the first set with pictures: 1,598 screenshots that a file tool returned (1,554 files in `data/interim/images_v7/`), 975,477 tokens of them, and 575 taught turns that answer one. `data/processed_r2g_v3_1/` (1,812 examples, 14.5M tokens, #86 and #93), `data/processed_r2g_v2/` and `data/processed_r2g/` are superseded.
- **Training** runs on a rented GPU: QLoRA rank 16 with `--max-tokens 32768`. Up to `v3.1` the base was the `UD-Q4_K_XL` GGUF, which is the only base a run has been made on. For a set with pictures `train/run_lora.py` loads `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` with its vision tower, which stays frozen (#100): the packed GGUF loader of unsloth takes text weights only. That loader and the picture collator are written against the source of unsloth 2026.12.16 and have not been run. The developer moved from Colab to RunPod on 2026-12-26, after Colab gave no A100 80 GB or G4 on any of four accounts that day. The local GPUs serve the model. Peak memory and speed at 32,768 tokens are the open measurement: the only reading is 29.3 GB at 16,384 tokens, so a card of 48 GB is the least that may fit, and nothing is rented before the set to train on is final.

---

## 5-Stage Data Pipeline Architecture — 2026-12-22

Planned Python pipeline (`scripts/01_audit_logs.py` → `02_redact_normalize.py` → `03_filter_rebalance.py`):

```
Raw Teacher logs (data/raw/, gitignored)
  └─▶ 1. Audit (read-only)         — stream JSONL; count record_types, model versions,
                                      thinking text vs empty signature, base64 images,
                                      compact markers, tool_result > 20k chars, is_error, mcp__*
  └─▶ 2. Sanitize & Redact         — drop progress / file-history-snapshot / base64 images;
                                      redact secrets/API keys/tokens; normalize local paths
  └─▶ 3. Normalize -> Qwen4 Schema — map user/assistant/tool_use/tool_result/thinking
                                      to Qwen4-35B-A3B chat template & tool-call format;
                                      decide map vs drop for MCP tools
  └─▶ 4. Segment, Filter & Rebalance — split main sessions at compact/task boundaries;
                                        head/tail + error-line truncation for oversized tool_result;
                                        upweight Recovery trajectories; rebalance project skew
  └─▶ 5. Split & Export            — session/task-level train/val split (never mid-file)
                                      + manifest recording exact build rules (data/processed/)
```

### Excluded `.claude\` Directories (never ingested)

- `file-history/` (1,253 files, 39.74 MB)
- `history.jsonl` (2.92 MB)
- `plugins/` (80,806 files, 1,101.14 MB)

---

## Hardware Constraints & Training Target — 2026-12-22

| Item | Detail |
|---|---|
| **Base model** | `Qwen4-35B-A3B` |
| **Teacher logs** | Claude Code session logs (Opus 4.6+, Fable 5+) |
| **Method** | SFT / Distillation with **LoRA adapter** |
| **Local hardware** | Intel Core i5-13500, RTX 4070 Super 12GB + RTX 5060 Ti 16GB (28GB total VRAM), DDR5 48GB |

Real LoRA/QLoRA memory footprint on dual-GPU 28GB VRAM + 48GB DDR5 still requires benchmarking before locking batch size, sequence length, and offloading configuration.

---

## Dataset Inventory Snapshot — 2026-12-22

Scan of `C:\Users\xenod\.claude\projects` (data window: `2026-11-28` – `2026-12-22`, ~25 days):

- **Total `.jsonl` files:** `646` (`1,748.86 MB`, ~1.75 GB)
  - **Main sessions:** `22` files (`714.40 MB`, avg ~`32.47 MB`/file; largest single file `264.73 MB`)
  - **Subagent logs:** `624` files (`1,034.45 MB`, avg ~`1.66 MB`/file; well-scoped single tasks)
- **Project folders:** `26` total (`9` contain `.jsonl` files)
- **Other supporting files under `projects\`:** `2,054` files (`1,833.58 MB`)

### Skew & Rebalance Pressure

| Project | `.jsonl` files | Size (MB) | Share | Last updated |
|---|---:|---:|---:|---|
| `D--Github-mip-research` | 286 | 815.81 | 46.6% | 2026-12-20 |
| `D--Github-Dynamic-KVCache` | 246 | 601.30 | 34.4% | 2026-12-20 |
| `D--Github-OrionFX` | 58 | 111.37 | 6.4% | 2026-12-08 |
| `D--Github-Lynos` | 11 | 85.45 | 4.9% | 2026-12-21 |
| `C--Users-xenod` | 20 | 69.57 | 4.0% | 2026-12-22 |
| `D--Github-Agentic-Management-Agentic-Management` | 15 | 45.97 | 2.6% | 2026-12-22 |
| `D--Github-xeno-skills` | 8 | 18.52 | 1.1% | 2026-12-05 |
| `D--Github-Minerva` | 1 | 0.83 | 0.05% | 2026-12-20 |
| `D--Github` | 1 | 0.02 | <0.01% | 2026-12-18 |

_(Folder sum differs from total by `0.02 MB` due to rounding.)_

`mip-research` + `Dynamic-KVCache` account for `532/646` files (**82.4%**) and `1,417.11 MB` (**81.0%** of bytes). Stage 4 must rebalance toward `OrionFX`, `Lynos`, `Agentic-Management`, and `xeno-skills`, and inspect `C--Users-xenod` separately.

### Truth Hierarchy & Data Safety Boundary

```
C:\Users\xenod\.claude\projects   — read-only source of truth (never mutated by pipeline)
data/raw/         (gitignored)    — local snapshot or symlink; sensitive (secrets/paths)
data/interim/     (gitignored)    — post-audit / post-redact / segmented artifacts
data/processed/   (gitignored)    — train.jsonl / val.jsonl + manifest (long-term training input)
Git repository    (public)        — code, configs, docs, tests ONLY — zero raw logs or data/
```
<!-- lang:end -->

<!-- lang:th -->
# MinosFT System Context — ภาษาไทย

## ภาษาและคำศัพท์

> **อภิธานศัพท์มาตรฐาน = `UBIQUITOUS_LANGUAGE.md`** (root) คำศัพท์ด้านล่างเป็นเอกสารอ้างอิงย่อ
> สำหรับไฟล์นี้ หากมีความขัดแย้งกัน ให้ยึด `UBIQUITOUS_LANGUAGE.md` เป็นหลัก

**Tool-first**:
พฤติกรรมเป้าหมายที่ `Qwen4-35B-A3B` เรียกใช้ Tool เพื่อตรวจไฟล์หรือรันคำสั่งและตรวจผลจากสภาพแวดล้อมจริงแทนการเดาหรือจำลองผลรันเองใน `<think>`
_หลีกเลี่ยง_: tool-spam, blind tool calling, no-think mode

**Recovery trajectory**:
ลำดับเหตุการณ์ใน log ที่ Tool คืนค่า `is_error` แล้วโมเดลอ่าน error จริง แก้ไข/ลองใหม่ และตรวจยืนยันว่าผ่าน (`call -> observe -> fix -> verify`)
_หลีกเลี่ยง_: happy-path-only sample, error log dump

**Teacher logs**:
ไฟล์ session logs ดิบของครูที่ใช้เป็นแหล่งข้อมูลสำหรับทำ distillation ใน MinosFT: session ของ Claude Code (Fable 5.2, Opus 5.6, Opus 5.5) ภายใต้ `C:\Users\xenod\.claude\projects`, session ของ Antigravity (Gemini 4) ภายใต้ `~/.gemini/antigravity/brain` และร้อยแก้วที่สร้างจาก Gemini Enterprise
_หลีกเลี่ยง_: synthetic transcripts, scraped chat dumps

### ตัวอย่างบทสนทนา

> **Dev A:** "เราตัด `<think>` block ทิ้งจาก teacher logs ให้หมดเลยดีไหม โมเดลจะได้ไม่คิดวน"
> **Dev B:** "ไม่ควร — การตัด `<think>` ทิ้งดื้อๆ ทำให้คุณภาพการคิดตก เราเก็บ reasoning ไว้ครบแล้วเทรนพฤติกรรม **Tool-first** และ **Recovery trajectories** ผ่าน LoRA SFT แทน"

---

## สถานะปัจจุบัน — 2026-12-26

สองหัวข้อด้านล่างเขียนเมื่อ 2026-12-22 ก่อนสร้าง pipeline จึงเก็บไว้เป็นบันทึกการออกแบบ สิ่งที่ต่างไปในวันนี้:

- **Thinking สอนจาก Claude เท่านั้น (#86, developer 2026-12-26)** `examples.thinking_models` คือ `claude-*` ส่วน Gemini 4 เป็นข้อมูลภาษา: คำตอบร้อยแก้วที่ไม่มี tool ถูกสอนโดยไม่มี thinking ของมัน และตัวอย่างที่ใช้ tool ของมันถูกตัดออกจากชุด คำแปลอังกฤษที่เก็บไว้ของ thinking ภาษาไทยจาก Opus 5.5 / Sonnet เขียนโดย Gemini Neon โดย developer ยืนยันเมื่อ 2026-12-26 ว่าให้เก็บไว้ เพราะเหตุผลในนั้นเป็นของ Claude
- **Teacher logs** คือ session ของ Claude Code (Fable 5.2, Opus 5.6, Opus 5.5 และ Sonnet บางส่วน), session ของ Antigravity (Gemini 4 ซึ่งเป็นงานจริงทั้งหมด) และร้อยแก้วที่สร้างจาก Gemini Enterprise ส่วน source ของ GPT (`codex`, `opencode`) ถูกปิด
- **pipeline สร้างเสร็จแล้ว** และรันตามลำดับ `01_audit_logs` → `02_redact_normalize` → `05_translate_claude_thinking apply` → `03_filter_rebalance` โดย `apply` แทน thinking ภาษาไทยของ Opus 5.5 / Sonnet ด้วยคำแปลอังกฤษที่เก็บไว้ ส่วน thinking ภาษาไทยของ Fable 5.2 และ Opus 5.6 ถูกสอนตามที่เขียน ใน `03` เทิร์นของ Claude ที่เรียก tool `mcp__*` ถูกเก็บเป็นบริบทและไม่ถูกสอน (#68) ส่วนคำสั่ง `mcp__claude-artifacts__*` ถูกลบออก
- **การคัดเลือก (#80):** ตัวอย่างที่ใช้ tool (slice `tool`, `recovery`, `planning`) ถูกเก็บก็ต่อเมื่อมี thinking, สอนอย่างน้อย 0.3 ตัวอักษรต่อ token และอยู่ใน 10 ตัวของ session ที่สอนได้มากที่สุดเมื่อเทียบกับขนาด กฎนี้ใช้กับทุกโมเดล น้ำหนักของโปรเจกต์และ multi-step boost ตอนนี้กำหนดลำดับของผู้สมัคร ไม่ได้กำหนดสัดส่วน
- **ผลลัพธ์:** `data/processed_r2g_v4/` (1,915 examples, 16.4M tokens, สร้าง 2026-12-26 พร้อม #98 และ #99): 4,199 เทิร์นที่ถูกสอน มี thinking 2,989 เทิร์น ทั้งหมดเขียนโดย Claude และมีตัวอย่างร้อยแก้วของ Gemini 1,101 ตัวที่ไม่มี thinking ชุดนี้เป็นชุดแรกที่มีรูป: ภาพหน้าจอ 1,598 ใบที่ file tool ส่งกลับมา (1,554 ไฟล์ใน `data/interim/images_v7/`) คิดเป็น 975,477 tokens และมี 575 เทิร์นที่ถูกสอนซึ่งตอบรูป ส่วน `data/processed_r2g_v3_1/` (1,812 examples, 14.5M tokens, #86 และ #93), `data/processed_r2g_v2/` และ `data/processed_r2g/` ถูกแทนที่แล้ว
- **การเทรน** รันบน GPU ที่เช่า: QLoRA rank 16 ด้วย `--max-tokens 32768` จนถึง `v3.1` ฐานคือ GGUF `UD-Q4_K_XL` ซึ่งเป็นฐานเดียวที่เคยรันจริง สำหรับชุดที่มีรูป `train/run_lora.py` โหลด `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` พร้อม vision tower ซึ่งถูกตรึงไว้ไม่เทรน (#100): ตัวโหลด GGUF แบบ packed ของ unsloth รับเฉพาะ weight ฝั่งข้อความ ตัวโหลดนี้และตัวป้อนรูปเขียนตาม source ของ unsloth 2026.12.16 และยังไม่เคยรัน developer ย้ายจาก Colab ไป RunPod เมื่อ 2026-12-26 หลังจาก Colab ไม่ให้ A100 80 GB หรือ G4 เลยในทั้งสี่บัญชีในวันนั้น ส่วน GPU ในเครื่องใช้รันโมเดล หน่วยความจำสูงสุดและความเร็วที่ 32,768 tokens คือค่าที่ยังต้องวัด: ค่าที่อ่านได้มีค่าเดียวคือ 29.3 GB ที่ 16,384 tokens ดังนั้นการ์ด 48 GB คือขั้นต่ำที่อาจใส่ลง และจะไม่เช่าอะไรก่อนที่ชุดที่จะเทรนจะเสร็จสมบูรณ์

---

## สถาปัตยกรรม Data Pipeline 5 ขั้นตอน — 2026-12-22

Python pipeline ที่วางแผนไว้ (`scripts/01_audit_logs.py` → `02_redact_normalize.py` → `03_filter_rebalance.py`):

```
Raw Teacher logs (data/raw/, gitignored)
  └─▶ 1. Audit (read-only)         — สตรีมสแกน JSONL; นับ record_types, รุ่นโมเดลจริง,
                                      thinking text เทียบกับ signature เปล่า, base64 images,
                                      compact markers, tool_result > 20k chars, is_error, mcp__*
  └─▶ 2. Sanitize & Redact         — ตัด progress / file-history-snapshot / base64 images ทิ้ง;
                                      ล้าง secret/API key/token; แปลง local path เป็น path กลาง
  └─▶ 3. Normalize -> Qwen4 Schema — แปลง user/assistant/tool_use/tool_result/thinking
                                      ให้ตรง chat template และ tool-call format ของ Qwen4-35B-A3B;
                                      ตัดสินใจว่าจะแมปหรือกรอง MCP tools
  └─▶ 4. Segment, Filter & Rebalance — หั่น main session ตาม compact/task boundary;
                                        truncate tool_result ที่ยาวโดยเก็บหัว–ท้ายและบรรทัด error;
                                        ถ่วงน้ำหนัก Recovery trajectories; rebalance สัดส่วนโปรเจกต์
  └─▶ 5. Split & Export            — แยก train/val ระดับ session หรือ task (ไม่ผ่ากลางไฟล์)
                                      + เก็บ manifest บันทึก rule ของแต่ละเวอร์ชัน (data/processed/)
```

### โฟลเดอร์ใน `.claude\` ที่ไม่นำเข้า Pipeline

- `file-history/` (`1,253` ไฟล์, `39.74 MB`)
- `history.jsonl` (`2.92 MB`)
- `plugins/` (`80,806` ไฟล์, `1,101.14 MB`)

---

## ข้อจำกัดฮาร์ดแวร์และเป้าหมายการเทรน — 2026-12-22

| รายการ | รายละเอียด |
|---|---|
| **Base model** | `Qwen4-35B-A3B` |
| **Teacher logs** | Claude Code session logs (Opus 4.6+, Fable 5+) |
| **Method** | SFT / Distillation ด้วย **LoRA adapter** |
| **Local hardware** | Intel Core i5-13500, RTX 4070 Super 12GB + RTX 5060 Ti 16GB (VRAM รวม 28GB), DDR5 48GB |

memory footprint จริงของ LoRA/QLoRA บนเครื่อง dual-GPU 28GB VRAM + 48GB DDR5 ยังต้องรัน benchmark ก่อนล็อก batch size, sequence length และ offloading configuration

---

## สรุปข้อมูลตั้งต้น (Dataset Inventory Snapshot) — 2026-12-22

ผลสแกน `C:\Users\xenod\.claude\projects` (ช่วงข้อมูล `2026-11-28` – `2026-12-22`, ประมาณ 25 วัน):

- **ไฟล์ `.jsonl` ทั้งหมด:** `646` ไฟล์ (`1,748.86 MB`, ~1.75 GB)
  - **Main sessions:** `22` ไฟล์ (`714.40 MB`, เฉลี่ย ~`32.47 MB`/ไฟล์; ไฟล์เดี่ยวใหญ่สุด `264.73 MB`)
  - **Subagent logs:** `624` ไฟล์ (`1,034.45 MB`, เฉลี่ย ~`1.66 MB`/ไฟล์; ขอบเขตงานเดี่ยวชัดเจน)
- **โฟลเดอร์โปรเจกต์ทั้งหมด:** `26` โฟลเดอร์ (มีไฟล์ `.jsonl` จริง `9` โฟลเดอร์)
- **ไฟล์ประกอบอื่นใต้ `projects\`:** `2,054` ไฟล์ (`1,833.58 MB`)

### ความเอียงของข้อมูลและแรงกดดันด้าน Rebalance

| โปรเจกต์ | จำนวนไฟล์ `.jsonl` | ขนาด (MB) | สัดส่วนขนาด | อัปเดตล่าสุด |
|---|---:|---:|---:|---|
| `D--Github-mip-research` | 286 | 815.81 | 46.6% | 2026-12-20 |
| `D--Github-Dynamic-KVCache` | 246 | 601.30 | 34.4% | 2026-12-20 |
| `D--Github-OrionFX` | 58 | 111.37 | 6.4% | 2026-12-08 |
| `D--Github-Lynos` | 11 | 85.45 | 4.9% | 2026-12-21 |
| `C--Users-xenod` | 20 | 69.57 | 4.0% | 2026-12-22 |
| `D--Github-Agentic-Management-Agentic-Management` | 15 | 45.97 | 2.6% | 2026-12-22 |
| `D--Github-xeno-skills` | 8 | 18.52 | 1.1% | 2026-12-05 |
| `D--Github-Minerva` | 1 | 0.83 | 0.05% | 2026-12-20 |
| `D--Github` | 1 | 0.02 | <0.01% | 2026-12-18 |

_(ผลรวมขนาดรายโฟลเดอร์ต่างจากยอดรวม `0.02 MB` จากการปัดเศษทศนิยม)_

`mip-research` + `Dynamic-KVCache` รวมกันคิดเป็น `532/646` ไฟล์ (**82.4%**) และ `1,417.11 MB` (**81.0%** ของขนาดทั้งหมด) ขั้นที่ 4 ต้อง rebalance เพิ่มน้ำหนักให้ `OrionFX`, `Lynos`, `Agentic-Management` และ `xeno-skills` รวมถึงตรวจ `C--Users-xenod` แยกต่างหาก

### ลำดับชั้นความจริงและขอบเขตความปลอดภัยของข้อมูล

```
C:\Users\xenod\.claude\projects   — แหล่งต้นฉบับ read-only (pipeline ห้ามแก้ไข)
data/raw/         (gitignored)    — snapshot หรือ symlink ในเครื่อง; ข้อมูลอ่อนไหว (secrets/paths)
data/interim/     (gitignored)    — ผลลัพธ์หลัง audit / redact / segment
data/processed/   (gitignored)    — train.jsonl / val.jsonl + manifest (input หลักสำหรับเทรน)
Git repository    (public)        — โค้ด, config, docs, tests เท่านั้น — ห้ามมี raw logs หรือ data/
```
<!-- lang:end -->
