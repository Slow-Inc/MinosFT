# MinosFT

LoRA SFT / Distillation pipeline สำหรับปรับพฤติกรรม `Qwen4-35B-A3B` ให้ทำงานแบบ **Tool-first** — เรียกเครื่องมือและตรวจผลจากสภาพแวดล้อมจริงแทนการคิดวนหรือจำลองผลรันเองใน `<think>`

> **ที่มาของชื่อ:** อ้างอิงจาก **Minos** ในตำนานกรีก (ผู้พิพากษาชี้ขาดและเจ้าแห่งเขาวงกต) สะท้อนเป้าหมายสองอย่างของโปรเจกต์คือ *ตัดสินผลจากหลักฐานจริงที่ Tool คืนกลับมา* และ *พาโมเดลออกจากเขาวงกตของการคิดวน* — อยู่ในซีรีส์เดียวกับ [Kyron](https://github.com/Slow-Inc/Kyron), [OrionFX](https://github.com/Slow-Inc/OrionFX), [Lynos](https://github.com/Slow-Inc/Lynos) และ `Hyperion`

---

## 1. โจทย์และแนวทางหลัก

โมเดลสาย reasoning มักเสีย token ไปกับการเดาไฟล์ จำลอง output ของคำสั่ง หรือคิดซ้ำไปมาใน `<think>` ทั้งที่เรียก Tool เช็กความจริงตรงหน้าได้เร็วและแม่นกว่า MinosFT จึงออกแบบการเทรนด้วยหลัก 3 ข้อนี้:

- **ไม่ตัด `<think>` ทิ้งดื้อๆ** — การหั่น reasoning block ออกมักทำให้คุณภาพการคิดตก แนวทางนี้จึงเน้นเปลี่ยนพฤติกรรมผ่าน SFT / Distillation จาก trajectory จริงที่มีจังหวะ `call -> observe -> fix -> verify`
- **เก็บ Recovery trajectories เป็นหลัก** — ตัวอย่างที่มี `is_error` จาก Tool แล้วโมเดลอ่าน error จริงก่อนแก้ให้ผ่าน ช่วยสอนให้เชื่อ feedback ของ Harness มากกว่าการเดาในหัว
- **เริ่มจาก LoRA adapter** — ใช้ LoRA แทน full-weight fine-tune เพื่อให้วนรอบทดลองเร็ว ลดการใช้ VRAM และคุมไม่ให้ความสามารถการใช้เหตุผลเดิมเสื่อม

---

## 2. เป้าหมายและสภาพแวดล้อม

| รายการ | รายละเอียด |
| :--- | :--- |
| **Base model** | `Qwen4-35B-A3B` |
| **Teacher logs** | Claude Code session logs (Opus 4.6+) |
| **Training method** | SFT / Distillation ด้วย LoRA adapter |
| **Target harnesses** | Deepseek Harness, OpenCode Browser, `Strata-xeno`, `xeno-skills` |
| **Local hardware** | Intel Core i5-13500, RTX 4070 Super 12GB + RTX 5060 Ti 16GB (VRAM รวม 28GB), DDR5 48GB |

*(หมายเหตุ: memory footprint จริงของ `Qwen4-35B-A3B` ตอนเทรน LoRA/QLoRA บนเครื่อง dual-GPU 28GB + RAM 48GB ยังต้องรัน benchmark เช็กก่อนล็อก batch size, sequence length และ offloading config)*

---

## 3. ข้อมูลตั้งต้น (Dataset Inventory)

ผลสแกนโฟลเดอร์ `C:\Users\xenod\.claude\projects` ณ วันที่ `2026-12-22` (ข้อมูลทั้งหมดเกิดในช่วง `2026-11-28` – `2026-12-22` ประมาณ 25 วัน):

- **ไฟล์ `.jsonl` ทั้งหมด:** `646` ไฟล์ — **`1,748.86 MB`** (~1.75 GB)
  - **Main sessions:** `22` ไฟล์ — `714.40 MB` (เฉลี่ย ~`32.47 MB`/ไฟล์)
  - **Subagent logs:** `624` ไฟล์ — `1,034.45 MB` (~1.03 GB, เฉลี่ย ~`1.66 MB`/ไฟล์)
- **โฟลเดอร์โปรเจกต์ทั้งหมด:** `26` โฟลเดอร์ (มีไฟล์ `.jsonl` จริง `9` โฟลเดอร์)
- **ไฟล์ประกอบอื่นใต้ `projects\`:** รวมทั้งหมด `2,054` ไฟล์ (`1,833.58 MB`)

### สัดส่วนแยกตามโปรเจกต์

| โปรเจกต์ | จำนวนไฟล์ `.jsonl` | ขนาด (MB) | สัดส่วนขนาด | อัปเดตล่าสุด |
| :--- | ---: | ---: | ---: | :--- |
| `D--Github-mip-research` | 286 | 815.81 | 46.6% | 2026-12-20 |
| `D--Github-Dynamic-KVCache` | 246 | 601.30 | 34.4% | 2026-12-20 |
| `D--Github-OrionFX` | 58 | 111.37 | 6.4% | 2026-12-08 |
| `D--Github-Lynos` | 11 | 85.45 | 4.9% | 2026-12-21 |
| `C--Users-xenod` | 20 | 69.57 | 4.0% | 2026-12-22 |
| `D--Github-Agentic-Management-Agentic-Management` | 15 | 45.97 | 2.6% | 2026-12-22 |
| `D--Github-xeno-skills` | 8 | 18.52 | 1.1% | 2026-12-05 |
| `D--Github-Minerva` | 1 | 0.83 | 0.05% | 2026-12-20 |
| `D--Github` | 1 | 0.02 | <0.01% | 2026-12-18 |

*(ผลรวมขนาดรายโฟลเดอร์ต่างจากยอดรวม `0.02 MB` จากการปัดเศษทศนิยม)*

### ไฟล์เดี่ยวที่ใหญ่ที่สุด (Top 5)

1. `264.73 MB` — `D--Github-Dynamic-KVCache\9c88fd5e-50f3-4729-a8e1-eef68642c605.jsonl`
2. `157.81 MB` — `D--Github-mip-research\76687504-9885-4568-8cca-b695ed82020c.jsonl`
3. `77.79 MB` — `D--Github-mip-research\55fab89e-7e00-4f77-be0a-2fdd050bb66a.jsonl`
4. `71.49 MB` — `D--Github-OrionFX\bd426afc-3b1e-43ac-8f60-2367261ec08f.jsonl`
5. `50.47 MB` — `D--Github-Dynamic-KVCache\...\subagents\agent-a246e522adbc9a18a.jsonl`

### ข้อมูลใน `.claude\` ที่ไม่นำเข้า Pipeline

- `file-history/` (`1,253` ไฟล์, `39.74 MB`)
- `history.jsonl` (`2.92 MB`)
- `plugins/` (`80,806` ไฟล์, `1,101.14 MB`)

### ข้อสังเกตสำคัญจากตัวเลขชุดนี้

- **Schema น่าจะนิ่ง:** log ทั้งหมดอยู่ในช่วงราว 25 วัน โอกาสเจอ format ข้ามหลายเวอร์ชันน่าจะต่ำ
- **Subagents เหมาะเป็นแกนหลักของชุดเทรน:** เฉลี่ยไฟล์ละ `1.66 MB` และมักจบเป็นงานเดี่ยวขอบเขตชัด ส่วน `main` เฉลี่ย `32.47 MB` (สูงสุด `264.73 MB`) มักมี compact boundary, output ยาว หรือ base64 image ปนอยู่ จึงต้องหั่นเป็นท่อนก่อนเทรน
- **ข้อมูลเอียงไปสาย Research / C++ / CUDA หนัก:** `mip-research` + `Dynamic-KVCache` รวมกันคิดเป็น `532/646` ไฟล์ (**82.4%**) และ `1,417.11 MB` (**81.0%** ของขนาดทั้งหมด) ตอนคัดชุดเทรนต้อง **rebalance** เพิ่มน้ำหนักให้ `OrionFX`, `Lynos`, `Agentic-Management` และ `xeno-skills` รวมถึงตรวจ `C--Users-xenod` แยกต่างหาก

---

## 4. Pipeline การเตรียมข้อมูล

1. **Audit (read-only)**
   สตรีมสแกน `.jsonl` เพื่อนับ `record_types`, รุ่นโมเดลจริง, สัดส่วน `thinking` ที่มี text จริงเทียบกับ `signature` เปล่า, ขนาด base64 image, `compact` markers, จำนวน `tool_result` ที่ยาวเกิน `20k` chars, สัดส่วน `is_error` และรายชื่อ MCP tools (`mcp__*`)
2. **Sanitize & Redact**
   ตัด `progress` / `file-history-snapshot` / base64 image ทิ้ง ล้าง secret, API key, token และแปลง local path เฉพาะเครื่อง (เช่น `C:\Users\xenod\...`) ให้เป็น path กลางที่สม่ำเสมอ
3. **Normalize -> Qwen4 Schema**
   แปลงโครงสร้าง `user` / `assistant` / `tool_use` / `tool_result` / `thinking` จาก Claude Code ให้ตรง chat template และ tool-call format ของ `Qwen4-35B-A3B` พร้อมตัดสินใจรายชื่อ MCP tool ว่าจะแมปหรือกรองออก
4. **Segment, Filter & Rebalance**
   - หั่น `main` session ตาม compact หรือ task boundary ให้เข้า target context window
   - จัดการ `tool_result` ที่ยาวผิดปกติ (truncate โดยเก็บหัว–ท้ายและบรรทัด error สำคัญ)
   - ถ่วงน้ำหนักตัวอย่าง **Recovery trajectories** และ rebalance สัดส่วนโปรเจกต์เพื่อลดความเอียงไปทาง `mip-research` / `Dynamic-KVCache`
5. **Split & Export**
   แยก `train` / `val` ในระดับ **session หรือ task** (ไม่ผ่ากลางไฟล์) เพื่อป้องกัน data leakage และเก็บ manifest บันทึก rule ที่ใช้สร้าง dataset แต่ละเวอร์ชัน

---

## 5. แนวทางวัดผล (Evaluation)

ก่อนและหลังเทรน LoRA ให้เทียบผลบนชุดโจทย์จริงชุดเดียวกันภายใต้ Deepseek Harness, OpenCode Browser และ `Strata-xeno`:

- **Tool-first rate:** สัดส่วนงานที่ต้องอ่านไฟล์หรือรันคำสั่งแล้วโมเดลเลือกเรียก Tool แทนการเดาคำตอบ
- **Hallucinated runtime / loop rate:** ความถี่ที่โมเดลจำลองผลรันเองหรือคิดวนใน `<think>` โดยไม่มี tool call คั่น
- **Recovery rate:** สัดส่วนครั้งที่เจอ error / `is_error` แล้วอ่านผลลัพธ์จริงกลับมาแก้จนผ่าน
- **Tool schema validity:** อัตราการส่ง tool call และ argument ถูกต้องตาม schema ของ harness
- **Reasoning regression check:** เทียบงานใช้เหตุผลทั่วไปที่ไม่ต้องเรียก Tool เพื่อให้แน่ใจว่าไม่เรียก Tool พร่ำเพรื่อและคุณภาพคำตอบเดิมไม่ตก

---

## 6. โครงสร้าง Repo ที่แนะนำ

```text
MinosFT/
├── configs/
│   ├── filter_rules.yaml        # เกณฑ์ตัด noise, truncation, MCP mapping และ rebalance weights
│   └── lora_qwen4_35b_a3b.yaml  # hyperparameter สำหรับการเทรน LoRA
├── data/                        # (gitignored ทั้งหมด)
│   ├── raw/                     # snapshot log หรือ symlink ชี้แหล่งต้นฉบับ
│   ├── interim/                 # ผลลัพธ์หลัง audit / redact / segment
│   └── processed/               # train.jsonl / val.jsonl ตาม schema ของ Qwen4
├── scripts/
│   ├── 01_audit_logs.py         # สแกน read-only เช็กโครงสร้างและ bloat
│   ├── 02_redact_normalize.py   # ล้าง secret/path + แปลงเข้า Qwen4 chat template
│   └── 03_filter_rebalance.py   # กรอง, หั่น session, ดึง recovery และ rebalance โดเมน
├── train/
│   └── run_lora.py              # entry point สำหรับเทรนและเซฟ adapter
├── eval/
│   └── harness_eval.py          # ทดสอบบน Deepseek Harness / OpenCode Browser
├── docs/
│   └── audit_report.md          # สรุปตัวเลขจาก 01_audit_logs.py ของแต่ละรอบ
├── .gitignore
└── README.md
```

---

## 7. สถานะและ Roadmap

- [x] กำหนดเป้าหมายและขอบเขต (`Qwen4-35B-A3B`, Tool-first, ไม่ตัด `<think>` ดิบ, ใช้ LoRA)
- [x] สแกน inventory เบื้องต้นของ Claude Code session logs (`646` ไฟล์, `1,748.86 MB`)
- [ ] รัน `scripts/01_audit_logs.py` เพื่อดูสัดส่วนจริงของ text, `thinking`, `signature`, base64, `is_error` และ MCP tools
- [ ] สรุปกฎ sanitize, truncation, MCP mapping และสัดส่วน domain rebalance ลง `configs/filter_rules.yaml`
- [ ] เขียน normalizer แปลงเข้า chat template ของ `Qwen4-35B-A3B` และสุ่มตรวจตัวอย่างจริงด้วยตา
- [ ] Benchmark memory และ throughput ของ LoRA/QLoRA บนเครื่อง local (28GB VRAM / 48GB DDR5)
- [ ] เทรน LoRA baseline รอบแรกและประเมินผลเทียบกับ base model บน Deepseek Harness / OpenCode Browser / `Strata-xeno`

---

## 8. ความปลอดภัยและข้อควรระวัง

- **ห้าม commit โฟลเดอร์ `data/` หรือไฟล์ `.jsonl` ดิบขึ้น Git** — session logs อาจมี API key, credential, โค้ด private และ path ของเครื่องส่วนตัว
- ก่อนแชร์ dataset หรือ sample ตัวอย่างออกนอกเครื่อง ให้ผ่านขั้น redact และสุ่มตรวจ diff/output อย่างน้อยหนึ่งรอบเสมอ

---

## โปรเจกต์ที่เกี่ยวข้อง

- [Kyron](https://github.com/Slow-Inc/Kyron)
- [OrionFX](https://github.com/Slow-Inc/OrionFX)
- [Lynos](https://github.com/Slow-Inc/Lynos)
- `Hyperion`
- `Strata-xeno` / `xeno-skills`
