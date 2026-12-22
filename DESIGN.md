# Design

<!-- lang:en -->
> **No frontend UI.** `MinosFT` is a Python ML / data-pipeline CLI repository.
> Instead of web visual design tokens (colors, typography, CSS components), this
> document captures the repository's **CLI, YAML config, and report-artifact
> conventions**. See **`PRODUCT.md`** for purpose, principles, and evaluation metrics.

## Artifact & Interface Conventions

### 1. CLI scripts (`scripts/`, `train/`, `eval/`)
- Use explicit numbered prefixes for sequential data-pipeline stages (`01_audit_logs.py`, `02_redact_normalize.py`, `03_filter_rebalance.py`).
- Default `01_audit_logs.py` to **read-only** streaming I/O so large `.jsonl` logs (up to `264.73 MB` single file) never exhaust memory or mutate source logs.
- Require explicit CLI arguments or YAML config paths rather than hardcoding machine-specific user paths (e.g. avoid embedding `C:\Users\xenod\...` inside scripts).
- Never print raw redacted secrets or unredacted session content to stdout/logs.

### 2. YAML configurations (`configs/`)
- `configs/filter_rules.yaml` — declarative rules for noise dropping, `tool_result` truncation (head/tail + error-line retention), MCP tool map/drop policy, and domain rebalance weights.
- `configs/lora_qwen4_35b_a3b.yaml` — declarative hyperparameters, LoRA target modules, sequence length, batch size, and offloading settings.
- Record a version/timestamp or rule digest in each processed dataset manifest so every training run maps back to the exact config that built it.

### 3. Reports & evaluation outputs (`docs/audit_report.md`, `eval/`)
- Express counts, byte sizes (`MB`), shares (`%`), and date windows in Markdown tables with explicit rounding footnotes when sub-totals differ.
- Compare base model vs LoRA adapter side-by-side on the exact same prompt/task set across the five metrics defined in `PRODUCT.md`.
- Mark unmeasured metrics honestly as `not measured` / `N/A` — never fabricate numbers.
<!-- lang:end -->

<!-- lang:th -->
> **ไม่มี frontend UI.** `MinosFT` เป็น repository แบบ Python ML / data-pipeline CLI
> แทนที่จะกำหนด visual design tokens ของเว็บ (สี, ฟอนต์, CSS components) เอกสารนี้บันทึก
> **มาตรฐานการออกแบบ CLI, YAML config และ report artifacts** ของโปรเจกต์
> ดูเป้าหมาย หลักการ และตัวชี้วัดได้ที่ **`PRODUCT.md`**

## มาตรฐานของ Artifact และ Interface

### 1. สคริปต์ CLI (`scripts/`, `train/`, `eval/`)
- ใช้ตัวเลขนำหน้าเพื่อบอกลำดับขั้นของ data pipeline (`01_audit_logs.py`, `02_redact_normalize.py`, `03_filter_rebalance.py`)
- ให้ `01_audit_logs.py` ทำงานแบบ **read-only** streaming I/O โดยค่าเริ่มต้น เพื่อรองรับไฟล์ `.jsonl` ขนาดใหญ่ (ไฟล์เดี่ยวใหญ่สุด `264.73 MB`) โดยไม่กินแรมจนล้นและไม่แก้ไขไฟล์ต้นฉบับ
- รับค่า path ผ่าน CLI arguments หรือไฟล์ YAML config แทนการ hardcode path เฉพาะเครื่อง (เช่น หลีกเลี่ยงการฝัง `C:\Users\xenod\...` ในสคริปต์)
- ห้ามพิมพ์ secret หรือเนื้อหา session ที่ยังไม่ผ่าน redact ออกทาง stdout/logs

### 2. ไฟล์คอนฟิก YAML (`configs/`)
- `configs/filter_rules.yaml` — กฎแบบ declarative สำหรับการตัด noise, truncate `tool_result` (เก็บหัว–ท้ายและบรรทัด error), นโยบายแมป/กรอง MCP tool และน้ำหนัก domain rebalance
- `configs/lora_qwen4_35b_a3b.yaml` — hyperparameter, LoRA target modules, sequence length, batch size และ offloading settings
- บันทึกเวอร์ชัน/เวลาหรือ rule digest ลงใน manifest ของ dataset ทุกเวอร์ชัน เพื่อให้ย้อนกลับไปตรวจ config ที่ใช้สร้างได้เสมอ

### 3. รายงานและผลประเมิน (`docs/audit_report.md`, `eval/`)
- แสดงจำนวน ขนาดไฟล์ (`MB`) สัดส่วน (`%`) และช่วงวันที่เป็นตาราง Markdown พร้อมหมายเหตุการปัดเศษเมื่อผลรวมย่อยต่างกัน
- เทียบผล base model กับ LoRA adapter แบบข้างเคียงกันบนชุดโจทย์เดียวกันครบทั้ง 5 ตัวชี้วัดที่กำหนดใน `PRODUCT.md`
- ระบุตัวเลขที่ยังไม่ได้วัดตามตรงว่า `not measured` / `N/A` — ห้ามแต่งตัวเลข
<!-- lang:end -->
