# Audit Brief สำหรับ Deepseek: ค้นหาพฤติกรรมร่วมของ Frontier Models ที่ Base Qwen4-35B-A3B ขาดเต็มๆ

> **Policy context (2026-12-29):** current Adaptive Thinking Tier/benchmark/Taste-SWE policy is [Adaptive Thinking Tier Policy](../research/adaptive-thinking-tier-policy.md) (task-demand T0–T3 per turn, effort as ceiling, benchmark logs as training data for weak areas, separate `swe_behavior`/`taste_frontend_3d` primary quotas, new external held-out eval). Measurements/findings below remain historical evidence where they predate this policy.


- **สถานะเอกสาร:** `WORKING_BRIEF` (ส่งให้ Deepseek วางแผนแตก subagent เองตามความเหมาะสมเพื่อตรวจสอบ session จริงในเครื่อง)
- **วันที่:** 2026-12-28
- **เป้าหมายหลัก:** ค้นหาและพิสูจน์จาก raw logs จริงว่า **"พฤติกรรมร่วมของ Frontier SWE Models (`Claude Opus 5.6 / Fable 5.2 / Opus 5.5`, `Gemini 4 Neon / Argon / Helium`, และเปรียบเทียบเชิงพฤติกรรมกับ `Codex / GPT` ใน v3)"** มีอะไรบ้างที่ `Qwen4-35B-A3B` ขาดเต็มๆ, พฤติกรรมไหนที่เรา **มองข้ามหรือกำลังเผลอคัดทิ้ง** ใน pipeline `v5`, และพฤติกรรมไหนที่ถ่ายทอดให้โมเดล active 3B (LoRA SFT) ได้ ROI สูงที่สุด
- **ขอบเขต & กติกา (บังคับ):**
  - **วางแผนแตก subagent เองได้อย่างอิสระ** ไม่จำกัดจำนวน แต่ทุก subagent ต้องเข้าไปเปิดอ่าน raw multi-turn sequences จริง (ห้ามสรุปจาก metadata หรือสมมติเอาเอง)
  - **Read-only audit เท่านั้น** — ห้ามเปิด paid API / GPU / Thunder Compute / RunPod และห้ามแก้โค้ดหรือ dataset ก่อนส่งรายงานสรุปกลับมา
  - **ซื่อตรง ไม่อวย ห้ามคาดเดา** — ทุกข้อสรุปต้องมีตัวเลขวัดจริง, session/line reference, และ sanitized excerpt ยืนยัน
  - **Data Safety (Public Repo):** ห้ามหลุด raw local path, ชื่อจริง, อีเมล, secret หรือ unredacted log ลงในรายงาน (ใช้ `<USER>`, `<REPO>`, `<WORKSPACE>`)

---

## 0. บทเรียนวิกฤตที่ต้องจำไว้ตลอดการตรวจสอบ: การ Edit ที่โคตรฉลาดของ Claude ที่เราเกือบคัดทิ้ง!

ก่อนหน้านี้เราเพิ่ม `unteach_bash_file_writes: true` (`BASH_FILE_HACK_RE`) ใน `configs/filter_rules_v5.yaml` และกรอง `bash_file_hacks >= ew_calls` ใน `scripts/v5_distill/extractor.py` โดยตีตราว่าการใช้ Bash (`python - <<'E'`, `sed -i`, `cat > file <<'EOF'`) เป็น "hack ที่ไม่ดี"

**ผลวัดจริงบน `full_normalized_v7_translated.jsonl` (58,513 Claude turns) และ A/B test บน `v5/train.jsonl` พิสูจน์ตรงกันข้ามอย่างสิ้นเชิง:**

1. **ความเสียหายจริงถ้าเปิด `unteach_bash_file_writes: true`:**
   - ทำลาย taught thinking turns ใน `data/processed_r2g_v5/train.jsonl` ไปถึง **896 / 1,957 turns (45.8% ของทั้งชุด!)**
   - **`claude-opus-5-6`** (ครูที่คะแนน Terminal-Bench 4.1 = **73.0%** / FrontierCode 2.0 = **57.6%** สูงสุด) โดนตัดทิ้ง **664 / 1,149 turns (57.8%)**
   - **`claude-fable-5-2`** โดนตัดทิ้ง **124 / 318 turns (39.0%)**
   - **`claude-opus-5-5`** โดนตัดทิ้ง **102 / 479 turns (21.3%)**
   - **`Narze Redesign` (`line=1134, 1156, 1194`)** ร่วงจาก **14 examples / 120 turns / 41 รูป UI** เหลือ **`0–1 example / 0 รูป`**!
2. **ทำไมการเลือกวิธี Edit ของ Claude ถึงฉลาดมาก (และเป็นพฤติกรรมร่วมของ Frontier Model):**
   - **เลือกเครื่องมือตามสถานการณ์จริง (Situational File Editing):**
     - สร้างไฟล์ใหม่ / refactor โครงสร้างใหญ่ → `Write` (**2,119 calls, สำเร็จ 98.6%**)
     - แก้จุดเดียวในไฟล์ที่เพิ่ง `Read` → `Edit` (**2,056 calls, สำเร็จ 96.9%**)
     - แก้หลายจุดแบบ atomic / แก้หลายไฟล์พร้อมกัน / แก้ไฟล์ที่เพิ่งเห็นจาก `grep`/`git diff` โดย **ไม่ต้องเสีย Context Window เรียก `Read` ไฟล์ทั้งไฟล์ซ้ำ** (เพราะ Claude Code บังคับ Read-before-Edit ไม่เช่นนั้น reject!) → ใช้ `Bash` `python - <<'E'` (เขียน transactional patcher เองพร้อม `assert s.count(a) == 1` + `encoding='utf8', newline='\n'`) หรือ `sed -i`
   - **ลดจำนวน Turn และลดเวลาต่อ Task จริง (Chained Verify in the SAME Turn):**
     - `Edit` / `Write` พ่วง verify ไม่ได้ (`0%`) ต้องเสียอีก 1–2 turn
     - **`Bash_python_patch` (4,936 calls)** พ่วง `&& pytest / biome / tsc / git diff / grep` ในเทิร์นเดียวกันถึง **79.0%!**
     - **`Bash_sed_inplace` (1,689 calls)** พ่วง verify **78.7%!**
     - **`Bash_python_write` (2,307 calls)** พ่วง verify **74.8%!**
   - **แยกไม่ออกระหว่าง "แก้ซอร์สโค้ด" กับ "เขียน Probe Script ทดลอง":**
     - **61% ของ `Bash_cat_heredoc`** (`1,663 / 2,708`) และ **66% ของ `Bash_redirect_other`** (`1,218 / 1,849`) คือการเขียน probe script ชั่วคราวใน `/tmp` / `scratchpad` เพื่อ **"วัดผลจริงแทนที่จะเดาในหัว"** — ซึ่งตรงข้ามกับโรค mental simulation ของ Qwen4 แต่กลับโดน regex ของเรากวาดทิ้งหมด!

**บทเรียนสำหรับ Deepseek:** ห้ามตีตราพฤติกรรม Frontier ว่า "แย่" จากความรู้สึกเด็ดขาด ถ้าพฤติกรรมนั้นปรากฏซ้ำๆ ใน Frontier Model และทำงานสำเร็จจริง ให้ลงไปดู **เหตุผลเชิงระบบ (context window, turn reduction, verification chaining, error rate)** ก่อนเสมอ แล้วค่อยประเมินแยกต่างหากว่ามันถ่ายทอดให้ `Qwen4-35B-A3B` (active 3B) ได้หรือมีเงื่อนไขข้อจำกัดอะไรบ้าง (เช่น Windows PowerShell vs Linux Bash)

---

## 1. สัญญาณตั้งต้นที่วัดได้แล้ว: 9 พฤติกรรมร่วมข้ามค่าย (Cross-Frontier Invariants) ที่ Qwen4-35B-A3B ขาดเต็มๆ

ตัวเลขด้านล่างวัดจริงจาก `full_normalized_v7_translated.jsonl` เทียบกับ base `Qwen4-35B-A3B` (DSH 10 sessions / 661 steps) — **ใช้เป็นจุดตั้งต้น และให้ Deepseek ขุดหาพฤติกรรมร่วมเพิ่มเติมที่เรายังไม่ได้วัดอีก!**

### 1.1 ตารางเทียบ Frontier ข้ามค่าย vs Base Qwen4-35B-A3B

| พฤติกรรมร่วม (Cross-Frontier Invariant) | Claude Fable 5.2 | Claude Opus 5.6 | Claude Opus 5.5 | Gemini 4 Neon/Argon | **Base Qwen4-35B-A3B** |
|---|---:|---:|---:|---:|---:|
| **1. Turn-1 ลงมือทันที (Action-first)** | **100.0%** | **100.0%** | **100.0%** | **97.1%** | เผา **19.6k–137k chars** บน Turn 1–2 |
| **2. Turn-1 ส่องของจริงก่อนแก้ (Inspect-first)** | **96.4%** | **95.3%** | **96.1%** | **94.3%** | 9/10 session ไม่ read/grep ก่อน write แรก |
| **3. Inspect ก่อน Edit แรกเสมอ** | **83.3%** | **73.5%** | **71.0%** | **100.0%** | **10.0%** (1/10 session) |
| **4. Silent Action ระหว่างทาง (ไม่พ่นน้ำคั่น tool)** | **83.7%** | **85.7%** | **89.6%** | **98.0%** | **54.8%** (`think:visible = 29.83×`) |
| **5. Parallel Tool Batching (Frontier รุ่นล่าสุด)** | **32.1%** | **51.8%** | 7.6% | **47.7%** | **23.8%** *(debug ยิงทีละ 1 = 74%)* |
| **6. แทบไม่ตั้งคำถามวนในหัว (`?` / 1k think)** | **0.02** | **0.01** | **0.00** | **0.00** | **2.99** (**สูงกว่า 150–300×!**) |
| **7. แทบไม่เดา (`maybe`/`what if` / 1k think)** | **0.04** | **0.11** | **0.02** | **0.01** | **0.75** (**สูงกว่า 7–75×!**) |
| **8. ตรวจ Git State (`git diff`/`status`/`log`)** | 3.6% *(bench ใหม่)* | **63.5%** | **78.4%** | **54.3%** | แทบไม่เช็ค → file-state drift / garbage code |
| **9. อัตรา Tool Error ต่ำ & ไม่ยิงพังซ้ำ** | **4.49%** (rep 4.8%) | **6.84%** (**rep 1.07%**) | **5.95%** (rep 5.8%) | **3.18%** | **10.2%** (**rep 12.1%**; vs raw Claude 0.4% = 30×) |
| **10. ไม่ติดลูปซ่อมของที่ทำพังเอง & ไม่อ่านไฟล์เดิมซ้ำ** | 3+ edit churn **0.0%** · edit med **119c** | 3+ edit churn **0.0%** · edit med **54c** | full code re-read **1.5%** · edit med **116c** | full code re-read **4.2%** | ซ่อม `edit` 14 ครั้งติดหลัง rewrite (`VP3 T2S4`), re-grep/re-read ซ้ำ (`JP2`, `Aether`) |
| **11. เช็ค Env ตั้งแต่ T0–T2 & Fail-Fast Verify** | precheck **83.9%** · 1st verify **2t** | precheck **95.9%** · 1st verify **3t** | precheck **68.5%** · 1st verify **5t** | precheck **37.1%** · 1st verify **3t** | เขียนหลายไฟล์ก่อนเช็ค, เจอ env/port error ช้า (`VP2`) |
| **12. General Style (ครบทั้ง 3 ค่าย + Codex 355 replies)** | Zero-sycophancy **100%** · Zero-filler **100%** · MD **100%** · Thai leak **0%** | Zero-sycophancy **100%** · Zero-filler **100%** · MD **98.4%** · BLUF **100%** · short `u0`→**137c** vs long→**1,968c** | Zero-sycophancy **100%** · Zero-filler **100%** | Zero-sycophancy **100%** · Zero-filler **100%** · BLUF **100%** · MD **81%** | Organization **7/100**, Thai leak **30.3–58.6%**, overclaim 3/14 + 1 omitted check |
| **13. Zero Bloated Solo-TodoWrite (`0 / 80,426 turns`!)** | **0.00%** (0 bloated) | **0.00%** (0 bloated) | **0.00%** (0 bloated) | **0.80%** (0 bloated) | **4 giant solo `todo_write` turns** เผารวม **219k chars** (`JP2 137k`, `VP3 41k`, `Synapse 23k`, `Aether 18k`) |
| **14. Underspecified (`≤220c`) & Turn-2+ Follow-Up Delta** | Underspec act **100%** · T2+ med **1,046c** | Underspec act **100%** (32/32) · T2+ med **306c** | Underspec act **100%** · T2+ med **167c** | T2+ med **430c** *(Codex 38c, 100% act)* | `VP3 T2S1` เผา **40,781 chars** แปลโจทย์ไทยแล้ว rewrite ทั้งไฟล์ 47KB |
| **15. Visual Loop (`Img→Fix→ReImg`) & Pre-Close Gate & No 3+ Err Streak** | Loop **90.9%** (par 72%) · Pre-close **64.3%** · 3+ err **0.0%** | Loop **91.1%** (par 53%) · Pre-close **68.6%** · 3+ err **5.0%** | Pre-close **48.1%** · 3+ err **3.7%** | 3+ err **0.0%** *(Codex 0.2%)* | จบโดยไม่ re-verify (`Nocturne`), พังติดกัน 3–4 รอบใน **40%+** ของ session (`Forma`, `Synapse`, `VP2`, `VP3`) |
| **16. Shell & Git Craft (Scoped Test/Diff, Slice, `--jq`, `2>&1`)** | `2>&1` **37.6%** · slice **34%** | scoped diff **80%** · slice **59%** · `--jq` **13.2%** · explicit `git add` **58%** | scoped test **62.2%** · slice **64.5%** · `--jq` **20.8%** · `2>&1` **21%** · lint **11.6%** | scoped test **58.1%** · `--jq` **20.8%** · `git -C` **113×** · explicit `git add` **58%** | แทบไม่ใช้ scoped diff / `--jq` / `2>&1` / port-check (`VP2` port 8765) |

### 1.2 ตารางกลยุทธ์การแก้ไฟล์ของ Claude (58,513 turns) และบริบท Cohort

| Strategy | Calls | Success % | Chained Verify % | Repo File % | `/tmp` / Scratchpad |
|---|---:|---:|---:|---:|---:|
| `Bash_python_patch` (`assert s.count()==1; replace`) | 4,936 | 83.9% | **79.0%** | 62.1% | 1,870 |
| `Bash_cat_heredoc` (`cat > file <<'EOF'`) | 2,708 | 89.3% | 30.6% | 38.6% | **1,663 (61%)** |
| `Bash_python_write` | 2,307 | 90.1% | **74.8%** | 58.6% | 954 |
| `Write_tool` | 2,119 | **98.6%** | 0.0% | 100.0% | 0 |
| `Edit_tool` | 2,056 | **96.9%** | 0.0% | 100.0% | 0 |
| `Bash_redirect_other` | 1,849 | 89.0% | **69.9%** | 34.1% | **1,218 (66%)** |
| `Bash_sed_inplace` (`sed -i`) | 1,689 | 86.7% | **78.7%** | 57.0% | 727 |

- **จุดเด่นเฉพาะทางของแต่ละ teacher ในข้อมูลจริง:**
  - **`Opus 5.6`:** Parallel batching **51.8%** (`Autonomous Harness 57.7%`, `2.05 TC/turn`), Compound turn (`Bench/FE 25.7%`), Filtered pipe (`1.39/turn`), Adaptive thinking (`edit` 89.6% med 675c vs `inspect` 22.5% med 0c), Repeat-fail ต่ำสุด (**1.07%**)
  - **`Fable 5.2`:** Full-file `Write` แม่น (med 9.5KB / p90 52KB โดยไม่ต้อง mental-sim เป็นแสนตัวอักษร), Verify-after-last-edit สูง (**46.3%**), Final reply อ้างไฟล์จริง **100%** + ตัวเลข **70%**
  - **`Opus 5.5`:** Surgical ranged `Read(offset, limit)` สูงมาก (**56.5%–70.4%** ใน Strata / DKV / OrionFX / mip-research), 1-shot recovery สูงสุด (**83–90.4%**), เช็ค `git diff/status` (**78.4%**)
  - **`Gemini 4 Neon/Argon`:** Turn-1 inspect **94.3%**, Inspect-before-first-edit **100%**, Parallel batching **47.7%**, Silent action **98.0%**, Tool error ต่ำสุด (**3.18%**)
  - **เทียบ Base `Qwen4-35B-A3B` (จุดอ่อนวัดผลจริง):** Over-elaboration/mental-sim **60.1%** ของ thinking (41 steps ≥10k กิน 57%), Artificial Analysis **3.17× verbose / 3.55× slower / Organization 7/100 / Terminal-Bench 21.2 / FrontierCode 16.1**, คิดหน้า `read_only` (med 1,352c) หนักพอๆ กับหน้า `write/edit` (med 1,358c), Read+Grep แค่ **2.4%** ของ tool calls, 16 string booleans (`"True"`), 12 repeated failed calls, และอ้างผลที่ยังไม่ผ่าน (`VP2`, `Aether`, `Nocturne`)

---

## 2. แหล่งข้อมูลจริงในเครื่อง (Read-Only Paths)

- **Claude + Gemini 4 normalized sessions (0-indexed line numbers):**
  - `data/interim/full_normalized_v7_translated.jsonl` (Claude 995 sessions / 56,522 turns + Antigravity Gemini 4 56 tool sessions + 158 language-only)
  - *ข้อควรระวังในการอ่าน JSONL:* ห้ามใช้ `Path.read_text().splitlines()` เพราะมี U+2028 ในบางบรรทัด — ให้วนอ่านทีละบรรทัดด้วย `with open(..., encoding="utf-8") as f: for i, line in enumerate(f):`
- **Codex / GPT-5.x reference logs (สำหรับเทียบ Cross-Frontier ครบ 3 ค่าย — read-only reference, ไม่ได้ใช้เทรน):**
  - `data/interim/full_normalized_v3.jsonl` (มี `codex` 487 sessions / 22,737 turns เพิ่มเติมจาก Claude + Gemini 4)
- **Base Qwen4-35B-A3B DSH logs & audit:**
  - `data/analysis/qwen4_logs/qwen4_findings.md`
  - `data/analysis/qwen4_logs/qwen4_step_metrics.jsonl`
  - `data/analysis/qwen4_logs/qwen4_examples.json`
  - `data/analysis/qwen4_logs/qwen4_metrics_summary.txt`
- **Claude baseline audit:**
  - `data/analysis/claude_logs/claude_findings.md`
  - `data/analysis/claude_logs/claude_session_metrics.json`
  - `data/analysis/claude_logs/claude_examples.json`
- **Dataset `v5` ปัจจุบัน, Stage 1 ใหม่, และโค้ด Filter/Extractor:**
  - `data/processed_r2g_v5/train.jsonl`, `data/processed_r2g_v5/val.jsonl`, `data/processed_r2g_v5/manifest.json`
  - `data/interim/guided_thinking_v5/v5_1_behavioral_roi/queue.jsonl`, `stage1.jsonl`
  - `scripts/03_filter_rebalance.py`, `configs/filter_rules_v5.yaml`, `scripts/v5_distill/extractor.py`, `scripts/v5_distill/gates.py`
- **ตัวอย่าง 0-indexed lines โปรเจกต์จริงที่น่าเข้าไปเปิดอ่านโดยตรงใน `v7`:**
  - **Strata (C++/CUDA + Rebase):** `1015` (GPU-only experts `#348`), `1031` (`#347`), `1092`, `1093`, `698`, `723`
  - **Dynamic-KVCache (Algorithm TDD):** `1011`, `1018`, `784`, `842` (และตรวจ `1199`, `1181` เฉพาะประเด็น yield vs `max_examples_per_session`)
  - **Narze (Dashboard UX/UI Redesign):** `1134`, `1156`, `1194` (Opus 5.6 + 41 รูป UI หลังปิด `unteach_bash_file_writes`)
  - **OrionFX (Long-horizon from scratch):** session `ace9b0f5c632e848` (ตรวจแยกส่วน SWE จริงออกจากส่วนท้ายที่เทรน ML model)

---

## 3. โจทย์การตรวจสอบ (Deepseek แตกงานเองตามความเหมาะสม)

ให้ตรวจสอบครบทั้ง **2 มิติหลัก** คือ **(A) ค้นหา Frontier Behaviors ที่ Qwen4-35B-A3B ขาดเต็มๆ** (ทั้ง 9 ข้อที่เริ่มเห็น และ **พฤติกรรมใหม่ๆ ที่เรายังมองข้าม**) และ **(B) Audit ว่า Pipeline ของเรากำลังเผลอคัดทิ้งพฤติกรรมดีๆ อะไรไปอีกบ้าง**:

### มิติที่ 1 — ค้นหา Frontier Behaviors ที่ทุกค่ายทำเหมือนกัน แต่ Qwen4-35B-A3B ขาดเต็มๆ
1. **Situational File Editing & Chained Verify:**
   - เปิดอ่านเคสจริงของ Claude (`Write` vs `Edit` vs `python - <<'E' assert` vs `sed -i` vs `/tmp` probe script) + เทียบกับ Gemini 4 (`replace_file_content` / `multi_replace` / `write_file`) และ Codex (`apply_patch` / shell) แล้วเทียบกับ Qwen4 (`VP3 T1S2/T2S3/T2S4`, `Frontend T1S2`, `Aether T1S30/T1S35`, `Strata T1S21`)
   - แยกให้ชัดว่าท่าไหนคือ **Frontier intelligence ที่ลด turn / ลดเวลา / ประหยัด context จริง** และท่าไหนที่เสี่ยงพังเมื่อย้ายไป Qwen4 active 3B หรือ Windows PowerShell
2. **Parallel Batching, Compound Turns & Turn Economics:**
   - เทียบว่า Opus 5.6 (51.8% parallel, 2.05 TC/turn) และ Gemini 4 Neon (47.7% parallel) รวมคำสั่งอย่างไรใน 1 turn (อ่านหลายไฟล์, อ่านหลาย screenshot, แก้+เทสต์พร้อมกัน) เทียบกับ Qwen4 ที่ debug ทีละ 1 call (74% single)
3. **Context-Window Hygiene & Surgical Reading:**
   - วิธีที่ Frontier คุม context ใน session ยาว 100–500 turns (`grep -n` → `Read(offset, limit)`, pipe กรอง log `| grep`/`| head`/`| sort | uniq -c`, ไม่ re-read ไฟล์ใหญ่ซ้ำ) เทียบกับ Qwen4 (`read+grep` แค่ 2.4% ของ calls, 9/10 session ไม่ read ก่อน write แรก)
4. **Hypothesis-Driven Debugging, Self-Inflicted Breakage Loops, Redundant Re-Reads & Verification Honesty:**
   - จังหวะ **Observe → Narrow Hypothesis → Minimal Probe/Fix → Verify → Honest Report** (รวมถึงการแยก env chatter ออกจาก bug จริง, การไม่ยิง args เดิมซ้ำหลัง error, การเช็ค `git diff/status` กัน file-state drift, และการรายงานข้อจำกัดตรงๆ ไม่แปลงผลพังเป็นผ่าน)
   - **วัดโดยตรง:** จำนวน turn ที่ Qwen4 เสียไปกับการ **"ซ่อมโค้ดที่ตัวเองทำพังซ้ำๆ + อ่านไฟล์เดิม/รูปเดิมซ้ำๆ"** เทียบกับ Frontier (ที่ 3+ consecutive edit churn = `0.0%` ใน Fable/Opus 5.6 และ redundant full-file code re-read = `1.5%` ใน Opus 5.5)
5. **General Style Invariants & Open Discovery (พฤติกรรมร่วมที่เรายังไม่ได้ตั้งชื่อ / ยังมองข้าม!):**
   - ตรวจ **General Style** ที่ใช้ได้กับทุกงาน (Zero-sycophancy 100%, Zero-filler closing 100%, Structured Markdown scannability 76–100%, Proportional reply length, Explicit scope/caveats, Clean Thai-EN code-switching) ควบคู่กับ **Open Discovery** เพื่อหาพฤติกรรมร่วมของ Frontier อื่นๆ ที่ซ่อนอยู่ใน raw logs ข้ามทั้ง Claude (`Opus 5.6`, `Fable 5.2`, `Opus 5.5`), Gemini 4 (`Neon/Argon`), และ Codex (`v3`) — เช่น วิธีแตกงานใหญ่เป็น milestone เล็กๆ ที่รันตรวจได้เร็ว, วิธีอ่าน traceback/build log, วิธีใช้ visual critique, วิธีจัดการ background process / cleanup, วิธีตัดสินใจหยุดเมื่อเสร็จจริงโดยไม่ over-engineer หรือไม่แก้เลยเถิด

### มิติที่ 2 — Audit กฎการคัดกรองใน Pipeline (`03_filter_rebalance.py`, `filter_rules_v5.yaml`, `extractor.py`)
ตรวจสอบ **ทุกกฎ** ที่กำลัง drop/mask turns หรือคัด sessions เพื่อหาว่านอกจาก `unteach_bash_file_writes` แล้ว เรากำลังเผลอ **"โยนพฤติกรรม Frontier ทิ้ง"** ตรงไหนอีก:
- **`unteach_bash_file_writes` (`BASH_FILE_HACK_RE`):** ควรปิด (`false`) เลย หรือปรับให้คัดเฉพาะกรณีพัง/เฉพาะเขียนทับไฟล์ใหญ่โดยไม่ตรวจ?
- **`min_taught_chars_per_token: 0.3`:** *(เช็คด่วน!)* พอเรา rewrite thinking ให้สั้นแบบ Decide-and-Act → `taught_chars` ลดลง กฎ `0.3` กำลังเผลอตัดตัวอย่างที่คิดสั้น-ทำเร็ว-คม ทิ้งด้วยหรือไม่?
- **`extractor.py` (`bash_file_hacks >= ew_calls`, `max_bash_ratio`, `min_edits`, pure zero-think):** กำลังกีดกัน `Strata` / `DKV` / `Opus 5.6` ดีๆ ออกไปแค่ไหน และทำให้ `v5_1_behavioral_roi` เอียงไปที่ `mip-research` (11/16 sessions) หรือไม่?
- **`VERIFY_RE` ใน `_loops()`:** กำลังพลาดการนับ `Edit→Verify` ในโปรเจกต์ C++/CUDA (`Strata 1015`), Biome/E2E (`Narze`), หรือ shell verify chain (`&& pytest`/`&& git diff`) มากแค่ไหน?
- **กฎอื่นทั้งหมด:** `blind_edit`, `blind_picture`, `truncated_context`, `CLAUDE_TEMP_PATH_RE`, `internal_path`, `guessed_path`, `waiting`, `polling`, `max_examples_per_session: 10`, `readonly_think_chars: 1200` — สุ่มตรวจ 5 เคสจริงต่อแต่ละเหตุผลการคัดทิ้งว่าคัดถูก (ขยะจริง) หรือคัดผิด (เพชรโดนกวาดทิ้ง)

### มิติที่ 3 — คัดราย Session โปรเจกต์จริง (`Strata`, `Dynamic-KVCache`, `Narze`, `OrionFX`) หลังแก้สมมติฐาน
- จำลองรัน `03_filter_rebalance.py` (ทั้งแบบปิด `unteach_bash_file_writes` และข้อเสนอใหม่) บนโปรเจกต์จริง + สุ่มอ่านต้น/กลาง/ท้าย session เพื่อคัด shortlist ที่ **สอนนิสัย Frontier ที่ Qwen4 ขาดได้จริง** โดยไม่ overfit repo และไม่เสียเงิน Stage 1/2 กับ harness noise (`polling`, `waiting`, ML training tail)

---

## 4. Output Contract (สิ่งที่ Deepseek ต้องส่งกลับมาหลังรวมผลทุก Subagent)

1. **Frontier Behavioral Gap Matrix (สิ่งที่ Frontier ทุกค่ายทำเหมือนกัน แต่ Qwen4-35B-A3B ขาดเต็มๆ):**
   - จัดอันดับตาม **ROI สำหรับ LoRA SFT บน 35B-A3B** (รวมทั้ง 9 ข้อตั้งต้น และ **พฤติกรรมใหม่ที่เพิ่งค้นพบจากการอ่าน raw log**)
   - แต่ละข้อต้องมี: ตัวเลขเทียบข้ามค่าย (Claude / Gemini 4 / Codex vs Qwen4), sanitized excerpt จริง, ความสามารถในการถ่ายทอดบน active 3B, และข้อควรระวังเรื่อง OS/Harness
2. **Verdict รายกฎของ Filter & Extractor (`KEEP` / `MODIFY` / `DISABLE`):**
   - ระบุชัดทุกกฎใน `03_filter_rebalance.py`, `configs/filter_rules_v5.yaml`, `extractor.py` พร้อมตัวเลขผลกระทบก่อน/หลัง และตัวอย่างจริงของเคสที่เคยโดนคัดทิ้งผิดพลาด
3. **Vetted Real-Project Shortlist (`v5_2`):**
   - รายชื่อ session ที่ผ่านการเปิดอ่านจริงจาก `Strata`, `Dynamic-KVCache`, `Narze`, `OrionFX` (0-indexed `line`, model, raw turns, simulated `03` survival, UI images, พฤติกรรมที่สอนได้, และประมาณการค่า Stage 1)
4. **No-Hype Decision Summary:**
   - สรุปชัดแบบตรงไปตรงมา: (ก) หลักฐาน sanitized 3–5 เคสที่พิสูจน์ว่า Claude edit/workflow ฉลาดกว่ากฎเดิมที่เราตั้งไว้, (ข) จุดเสี่ยงจริง 2–3 เคสถ้าปล่อยพฤติกรรมบางอย่างเข้า Qwen4 โดยไม่ระวัง (ถ้ามีหลักฐานจริง), และ (ค) ลำดับการปรับ filter + คัดชุดเพิ่มที่คุ้มที่สุดก่อนเปิด **Thunder Compute (Stage 2 Round 3)**
