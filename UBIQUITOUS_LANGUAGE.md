<!-- lang:en -->
# Ubiquitous Language

Canonical term glossary for MinosFT. When a term appears in **bold**, use it exactly
as written — in code identifiers, PR descriptions, issue titles, and team conversations.

## Core concepts

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Tool-first** | Model behavior that calls tools to read files or run commands and checks real environment feedback instead of guessing or simulating execution inside `<think>`. | tool-spam, blind calling, no-think mode |
| **Recovery trajectory** | A sequence containing `is_error` from a tool followed by reading the real error, fixing the mistake, and verifying success (`call -> observe -> fix -> verify`). | happy-path sample, error dump |
| **Teacher logs** | Raw Claude Code session logs (Opus 4.6+, Fable 5+) used as distillation input (`646` `.jsonl` files, `1,748.86 MB` as of `2026-12-22`). | synthetic chats, scraped transcripts |
| **Base model** | `Qwen4-35B-A3B`, the reasoning model adapted via **LoRA adapter** training. | teacher model, student checkpoint |
| **Harness** | Execution runtime wrapping the model and providing real tools and error feedback — target harnesses are Deepseek Harness, OpenCode Browser, `Strata-xeno`, and `xeno-skills`. | wrapper script, prompt template |
| **LoRA adapter** | Low-rank parameter-efficient fine-tune attached to the **Base model** to iterate faster, lower VRAM usage, and preserve base reasoning. | full fine-tune, weight merge |
| **Hallucinated runtime** | Failure mode where the model fabricates command output or loops inside `<think>` without issuing a tool call to check reality. | creative output, verbose thinking |

## Data pipeline stages

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Audit** | Read-only streaming scan (`scripts/01_audit_logs.py`) measuring `record_types`, model versions, `thinking` text vs empty `signature`, base64 images, `compact` markers, oversized `tool_result`, `is_error`, and `mcp__*` tools. | cleanup pass, dry-run export |
| **Sanitize & Redact** | Pipeline stage dropping noise (`progress`, `file-history-snapshot`, base64 images), stripping API keys/tokens/credentials, and normalizing local machine paths (e.g. `C:\Users\xenod\...`). | anonymize-only, trimming |
| **Normalize** | Converting Claude Code `user`/`assistant`/`tool_use`/`tool_result`/`thinking` records into the `Qwen4-35B-A3B` chat template and tool-call schema, including MCP tool map/drop rules. | reformat, flatten |
| **Compact boundary** | Session truncation/compaction marker inside long **Main sessions** used as a safe split point when segmenting to fit the target context window. | hard token cut, random slice |
| **Rebalance** | Adjusting project/domain sampling weights so Research/C++/CUDA logs (`mip-research` + `Dynamic-KVCache`, 81.0% of bytes) do not dominate general engineering logs (`OrionFX`, `Lynos`, `Agentic-Management`, `xeno-skills`). | dedup, downsampling-only |
| **Main session** | Top-level Claude Code session log (22 files, avg `32.47 MB`, max `264.73 MB`), which requires segmentation at **Compact boundaries** or task boundaries. | parent prompt, full dump |
| **Subagent log** | Child agent session log (624 files, avg `1.66 MB`), typically a focused single task well-suited as the core of the training set. | worker cache, side log |

## Relationships

- **Teacher logs** consist of **Main sessions** and **Subagent logs**.
- A **Recovery trajectory** demonstrates **Tool-first** behavior when feedback comes from a **Harness**.
- **Audit** precedes **Sanitize & Redact**, which precedes **Normalize**, **Rebalance**, and session-level train/val splitting.
- Training attaches a **LoRA adapter** to the **Base model** to reduce **Hallucinated runtime** rate without stripping `<think>`.

## Flagged ambiguities

- **"tool-first" vs "always call tools"**: **Tool-first** means calling tools when ground truth requires inspecting files or running commands — reasoning regression checks ensure the model does not call tools unnecessarily on pure reasoning tasks.
- **"split"**: Always specify **session/task-level split** (for train/val export without data leakage) vs **Compact boundary segmentation** (splitting oversized **Main sessions** to fit context windows).
<!-- lang:end -->

<!-- lang:th -->
# Ubiquitous Language — คำศัพท์มาตรฐาน

อภิธานศัพท์มาตรฐานสำหรับ MinosFT เมื่อคำใดแสดงเป็น **ตัวหนา** ให้ใช้คำนั้นตรงตามที่เขียน
ใน code identifiers, คำอธิบาย PR, ชื่อ issue และบทสนทนาของทีม

## แนวคิดหลัก

| คำศัพท์ | ความหมาย | คำที่ควรหลีกเลี่ยง |
|------|-----------|-----------------|
| **Tool-first** | พฤติกรรมที่โมเดลเรียกใช้ Tool เพื่ออ่านไฟล์หรือรันคำสั่งและตรวจผลจากสภาพแวดล้อมจริงแทนการเดาหรือจำลองผลรันเองใน `<think>` | tool-spam, blind calling, no-think mode |
| **Recovery trajectory** | ลำดับเหตุการณ์ที่มี `is_error` จาก Tool แล้วโมเดลอ่าน error จริง แก้ไข และตรวจยืนยันจนผ่าน (`call -> observe -> fix -> verify`) | happy-path sample, error dump |
| **Teacher logs** | ไฟล์ Claude Code session logs ดิบ (Opus 4.6+, Fable 5+) ที่ใช้เป็นแหล่งข้อมูลสำหรับทำ distillation (`646` ไฟล์ `.jsonl`, `1,748.86 MB` ณ `2026-12-22`) | synthetic chats, scraped transcripts |
| **Base model** | `Qwen4-35B-A3B` ซึ่งเป็นโมเดลสาย reasoning ที่ถูกปรับพฤติกรรมด้วย **LoRA adapter** | teacher model, student checkpoint |
| **Harness** | ระบบรันไทม์ที่ห่อหุ้มโมเดลและส่งมอบ Tool กับ error feedback จริง — เป้าหมายคือ Deepseek Harness, OpenCode Browser, `Strata-xeno` และ `xeno-skills` | wrapper script, prompt template |
| **LoRA adapter** | การเทรนแบบ parameter-efficient ด้วย low-rank adapter ต่อบน **Base model** เพื่อให้วนรอบทดลองเร็ว ลด VRAM และคุมไม่ให้ความสามารถเดิมเสื่อม | full fine-tune, weight merge |
| **Hallucinated runtime** | ความผิดพลาดที่โมเดลจำลองผลรันคำสั่งเองหรือคิดวนใน `<think>` โดยไม่มี tool call คั่นเพื่อตรวจความจริง | creative output, verbose thinking |

## ขั้นตอนใน Data Pipeline

| คำศัพท์ | ความหมาย | คำที่ควรหลีกเลี่ยง |
|------|-----------|-----------------|
| **Audit** | การสตรีมสแกนแบบ read-only (`scripts/01_audit_logs.py`) เพื่อนับ `record_types`, รุ่นโมเดลจริง, `thinking` text เทียบ `signature` เปล่า, base64 images, `compact` markers, `tool_result` ยาวเกินเกณฑ์, `is_error` และ `mcp__*` tools | cleanup pass, dry-run export |
| **Sanitize & Redact** | ขั้นตอนตัด noise (`progress`, `file-history-snapshot`, base64 images) ล้าง API key/token/credential และแปลง local machine path (เช่น `C:\Users\xenod\...`) เป็น path กลาง | anonymize-only, trimming |
| **Normalize** | การแปลงโครงสร้าง `user`/`assistant`/`tool_use`/`tool_result`/`thinking` จาก Claude Code เข้าสู่ chat template และ tool-call schema ของ `Qwen4-35B-A3B` พร้อมกฎแมป/กรอง MCP tools | reformat, flatten |
| **Compact boundary** | เครื่องหมาย compaction ภายใน **Main sessions** ที่ยาว ใช้เป็นจุดหั่นอย่างปลอดภัยเพื่อให้เข้ากับ target context window | hard token cut, random slice |
| **Rebalance** | การปรับน้ำหนักสุ่มตัวอย่างข้ามโปรเจกต์เพื่อไม่ให้สาย Research/C++/CUDA (`mip-research` + `Dynamic-KVCache`, 81.0% ของขนาดไฟล์) กลบโดเมนอื่น (`OrionFX`, `Lynos`, `Agentic-Management`, `xeno-skills`) | dedup, downsampling-only |
| **Main session** | ไฟล์ log ระดับบนสุดของ Claude Code (22 ไฟล์, เฉลี่ย `32.47 MB`, สูงสุด `264.73 MB`) ซึ่งต้องหั่นตาม **Compact boundary** หรือ task boundary | parent prompt, full dump |
| **Subagent log** | ไฟล์ log ของ subagent (624 ไฟล์, เฉลี่ย `1.66 MB`) ซึ่งมักจบเป็นงานเดี่ยวขอบเขตชัดและเหมาะเป็นแกนหลักของชุดเทรน | worker cache, side log |

## ความสัมพันธ์

- **Teacher logs** ประกอบด้วย **Main sessions** และ **Subagent logs**
- **Recovery trajectory** แสดงให้เห็นพฤติกรรม **Tool-first** เมื่อรับ feedback จาก **Harness**
- **Audit** ต้องทำก่อน **Sanitize & Redact** ซึ่งทำก่อน **Normalize**, **Rebalance** และการแยก `train`/`val` ระดับ session
- การเทรนติด **LoRA adapter** บน **Base model** เพื่อลดอัตรา **Hallucinated runtime** โดยไม่ตัด `<think>` ทิ้ง

## ข้อกำหนดที่อาจกำกวม

- **"tool-first" กับ "เรียก Tool ทุกครั้ง"**: **Tool-first** หมายถึงเรียก Tool เมื่อความจริงต้องอาศัยการตรวจไฟล์หรือรันคำสั่ง — ต้องมี reasoning regression check เพื่อให้แน่ใจว่าโมเดลไม่เรียก Tool พร่ำเพรื่อในงานใช้เหตุผลทั่วไป
- **"split"**: ต้องระบุให้ชัดเสมอว่าหมายถึง **การแยก train/val ระดับ session/task** (ป้องกัน data leakage) หรือ **การหั่น Main sessions ตาม Compact boundary** (ให้พอดีกับ context window)
<!-- lang:end -->
