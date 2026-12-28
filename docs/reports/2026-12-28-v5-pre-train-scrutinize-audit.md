# รายงาน `/scrutinize` ตรวจสอบ MinosFT v5 ก่อนรัน Stage 3B (Retry #2) และก่อนเทรน H100 NVL

- **วันที่:** 2026-12-28
- **สถานะ:** `SNAPSHOT` (`REWORK / FIX-THEN-SHIP`)
- **ขอบเขตการตรวจสอบ:** ตรวจสอบแบบ outsider-perspective end-to-end 3 มิติพร้อมกัน (Training & GPU Runtime, Distillation & Rebalance Pipeline, และ Forensic Live Dataset Audit) เทียบกับซอร์สโค้ดจริง, `transformers v5.27.0`, `unsloth` / `unsloth-zoo`, `Qwen4-35B-A3B` `config.json`, `qwen4_tokenizer_compat`, log จริงของ Round 2g H100 NVL, และไฟล์ข้อมูลจริงบนดิสก์ (`full_normalized_v7_translated.jsonl`, `images_v7/`, `guided_thinking_v5/{all_train,v5_1_opus55,combined_v5_v51}`, `processed_r2g_v4/`)

> **คำตัดสินรวม (Verdict): `REWORK / FIX-THEN-SHIP`**
> ห้ามรัน Stage 3A/3B บน `retry2_outputs.jsonl`, ห้าม build `data/processed_r2g_v5`, และห้ามเช่าเครื่อง RunPod H100 NVL จนกว่าจะแก้ **10 Blockers** ด้านล่างครบ หากปล่อยรันทันทีจะชน **Step-1 OOM แน่นอน (~138 GiB > 93.1 GiB)**, แพตช์ FP32 MoE Router เป็น no-op `0/40` ชั้น, `03_filter_rebalance.py` จะล้าง `<think>` ประวัติเป็น `<think></think>` ว่างถึง `64–90%` (`vLLM #72149`) + นับ token ภาพขาด `+1/รูป` (เสี่ยงทะลุ `32,768`), และ `dpo_pairs.jsonl` จะโดนปนเปื้อนด้วย `verbatim_copy` และคู่คะแนน `9/10`

---

## 1. สิ่งที่ตรวจสอบแล้วว่าผ่านสะอาด 100% (Verified Clean Invariants)

| หัวข้อที่ตรวจ | ผล | หลักฐานที่วัดจริง |
|---|---|---|
| **Schema & Coverage ของ Attempt #1 + Retry #2** | **PASS** | `0` malformed JSON, `0` duplicate/missing `turn_key`, `0` empty `base_think`/`final_think` ในทั้ง 18 ไฟล์ JSONL; `retry2_outputs.jsonl` (`2,614` แถว) ตรงกับคิว `all_train` (`2,392`) + `v5_1_opus55` (`222`) ครบ `100%` (`attempt=2` ทั้งหมด, `0` ซ้ำกับ `accepted.jsonl`) |
| **ความสมบูรณ์ของภาพ `images_v7/` & ViT Budget** | **PASS** | ภาพที่อ้างอิงมีอยู่จริงครบ **`3,192 / 3,192` ไฟล์**, `0` PIL `verify()` error, `0` orphan, ขนาดสูงสุด `1024×1024` (`1,024` image pads; `0` รูปเกิน `2,000` pads); session ใหญ่สุด (`96` รูป) ถูก cap เหลือ `6` รูป (`<= 6,144` pads) โดย `03` |
| **Tool-Call JSON Hygiene (`basalt #1795`, `gufo #1678`)** | **PASS** | `0` Python booleans (`True`/`False`/`None`), `0` JSON tool args ที่ parse ไม่ได้, `0` closing code fence (`` ``` ``) ชน `<tool_call>` ทั้งใน `all_train`, `v5.1`, และ `processed_r2g_v4/{train,val}.jsonl` |
| **Chinese / Hanzi Leak ใน Attempt #1 Accepted** | **PASS** | **`0 / 2,068` เทิร์น** ที่หลุดอักษรจีนโดยไม่ได้ตั้งใจ (`5` จุด CJK + `2` จุด Kana ใน `all_train/accepted.jsonl` เป็นคันจิญี่ปุ่นที่ตั้งใจทั้งหมดจากโปรเจกต์ Ryokan/Pagoda/Suikin) |
| **Privacy & Secrets Hygiene** | **PASS** | `0` OS username จริง, `0` hostname จริง (`DESKTOP-*`), `0` API key / Bearer / Fernet token, `0` เบอร์โทรจริง (ที่มีใน `v4` เป็นเบอร์สมมติ `080-000-0000`) |
| **`chat_mask.py` Shift Alignment & Stochastic Q8 Merge** | **PASS** | ทดสอบบน `242` แถว val + `100` แถว train จริง (`124` เคสถูก `shell_head` ตัด): `0` off-by-one shift/mask/weight error; `ADAPTER_MODULES` (`130` โมดูล, `outside == []`); `merge_lora_gguf.py` stochastic `round_q8` คงสัดส่วน ΔW ได้ `0.9936–1.0049` ครบทั้ง `100` เทนเซอร์ (ไม่ติด BF16 ULP cliff) |

---

## 2. ทางเลือกที่เรียบง่ายและคุ้มค่ากว่าก่อนลงมือแก้รายจุด (Simpler-Alternative Pass)

1. **ไม่ต้องเสียเงินเปิด GPU ทำ Retry #3 เพื่อสู้กับเกณฑ์ `too_short` ของตัวเอง:** จากการ dry-run `run_tier1_gates` บน `retry2_outputs.jsonl` (`2,614` เทิร์น) พบว่า `1,034` เทิร์น (`976` `all_train` + `58` `v5.1`) ตก Tier-1 ก่อนถึง Judge โดย **`480 / 673` เคส `too_short` เป็นงานเขียนใหม่ที่สมบูรณ์ยาว `400–1,972` chars** (`188` เคสยาว `>= 800` chars) ที่ถูกตีตกเพราะ `0.50 * len(stage1)` ไปลงโทษความกระชับเมื่อ Stage 1 เขียนยืด (`2,800–11,036` chars) การ cap เพดาน `min_chars` ไว้ที่ `min(350, int(0.50 * len(ref)))` แล้วให้ Stage 3B (`premise_coverage == 3`) ตัดสินความครบถ้วนจริง จะกู้คืนข้อมูลดีๆ ได้หลายร้อยเทิร์นในงบ **`\$0`**
2. **แก้ต้นตอ `vLLM #72149` (empty `<think></think>`) ที่ `03_filter_rebalance.py` ก่อน:** ต่อให้ `v5.1` ผ่าน Stage 2 ครบ `100%`, ฟังก์ชัน `_shortened()` (`03_filter_rebalance.py:490-491, 687`) จะล้าง `reasoning_content` ที่ยาวกว่า `400` chars ในประวัติเทิร์นก่อนหน้าเป็น `""` หมดเกลี้ยง ทำให้ `v4/train.jsonl` มีโซ่ `<think></think>` ถึง **`90.1%`** และทำลาย `v5` ถึง **`64.4%`** การแก้ ~10 บรรทัดให้ตัดสั้นแบบไม่ว่าง (`_cut_middle`) แก้ปัญหาใหญ่กว่าการวิ่งไล่ acceptance 100% หลายเท่า
3. **คำนวณ SAD Weighted Loss จาก `hidden_states` แบบ chunked checkpoint แทน full FP32 logits:** แทนที่จะ pop `labels` แล้ว materialize logits `[1, 32768, 248320]` (`~91 GiB` OOM) ให้ดึง `hidden_states` (`[1, S, 2048]` = `128 MiB`) ผ่าน `UNSLOTH_RETURN_HIDDEN_STATES=1`, คัดเฉพาะ token ที่ `shift_labels != IGNORE` (~23%), แล้วรัน `lm_head` + FP32 weighted CE ทีละ `1024`-token chunk ภายใต้ `torch.utils.checkpoint.checkpoint(..., use_reentrant=False)` — ลด peak VRAM ลง `38×` (`~91 GiB → ~2.4 GiB`) และประหยัด FLOPs ของ `lm_head` ~4×

---

## 3. รายละเอียดปัญหาเรียงตามลำดับการทำงาน (Phase A → Phase B → Phase C)

### Phase A — ต้องแก้ก่อนรัน Stage 3A/3B บน `retry2_outputs.jsonl` (`2,614` เทิร์น)

#### `[BLOCKER A1]` `verify_stage2_batch` จะปนเปื้อน `dpo_pairs.jsonl` ด้วยคู่ `(chosen=10, rejected=9)` และ `verbatim_copy`
- **ตำแหน่ง:** `scripts/v5_distill/pipeline.py:1726-1746` (และ `1066-1081`)
- **ผลกระทบ:** Docstring ระบุว่าเก็บคู่ `(chosen 9–10, rejected < 7)` แต่โค้ดเช็กแค่ `if score >= 9 and prior_list` แล้วหยิบ `prior_list[0]` ทันทีโดยไม่ตรวจคะแนนฝั่ง rejected การเทรน DPO บนคู่ที่ `rejected` คือคำตอบดี `9/10` หรือ Stage-1 reasoning ที่ถูก copy ตรงๆ (`judge=None` → ถูกแปะ `rejected_score=0`) จะทำลายคุณภาพการคิด
- **หลักฐาน:** ตรวจความล้มเหลวของ Attempt #1 ใน `stage2_attempts.jsonl`:
  - `all_train`: **`525 / 540` (`97.2%`)** ของ Judge fail ได้คะแนน **`>= 7`** (`9: 404`, `8: 98`, `7: 23`; มีแค่ **`15`** เทิร์นที่ได้ `< 7`) และ **`918–919 / 1,852` (`49.6%`)** ของ Tier-1 fail ตกแค่ `verbatim_copy` อย่างเดียว
  - `v5_1_opus55`: **`59 / 67` (`88.1%`)** ของ Judge fail ได้ **`>= 7`** (`9: 50`, `8: 7`, `7: 2`; มีแค่ **`8`** เทิร์นที่ได้ `< 7`) และ **`114 / 155` (`73.5%`)** ของ Tier-1 fail ตกแค่ `verbatim_copy`
- **แนวทางแก้:** กรอง `prior_list` เฉพาะ negative ที่แท้จริง: `(a.get("judge") is not None and int(a["judge"].get("total", 10)) < 7)` หรือ Tier-1 fail ที่เป็น defect จริง (loop, progress line, fenced code, meta leak, missing Thai — ตัด `verbatim_copy`-only ออก), เลือกตัวที่คะแนนต่ำสุดแทน `prior_list[0]`, และตรวจว่า `rejected.strip() != chosen.strip()`

#### `[BLOCKER A2]` `OpenCodeServeClient` + `verify_stage2_batch` กลืน Judge Error เงียบๆ, ผสม `attempt: 2` กับ `attempt: 3` ในคิว retry, และมี race เมื่อ input ซ้ำ
- **ตำแหน่ง:** `scripts/v5_distill/providers.py:829-915`, `scripts/v5_distill/pipeline.py:1581-1590, 1691-1708, 1796-1814`, `scripts/06_guided_thinking_rewrite.py:356`
- **ผลกระทบ:** ระหว่างยิง Judge `2,614` ครั้งแบบ concurrent หากเจอ malformed JSON หรือ serve slot สะดุดเพียง 5–20 เทิร์น โค้ดจะทิ้งเทิร์นนั้นเงียบๆ โดยไม่ log `turn_key`, exit code ยังเป็น `0`, และค้างแถว `"attempt": 2` ปนกับ `"attempt": 3` ใน `stage2_retry_batch_input.jsonl`
- **หลักฐาน:**
  1. `providers.py:829-830`: `_ensure_slot_server(slot_idx)` อยู่นอก `try:` จึงไม่เคย retry เมื่อ slot restart พลาด
  2. `providers.py:846, 860, 886-915`: response ที่ไม่ใช่ JSON หรือมีแค่ `reasoning` แต่ `text` ว่าง (`ValueError` ที่ `parse_json_object`) ไม่ถูก retry
  3. `pipeline.py:1691-1699`: `_verify_one` catch `Exception` ทั้งหมดแล้วไม่เขียน log ใดๆ ไม่มี recovery pass ท้าย batch
  4. `pipeline.py:1581-1588, 1701`: ไม่ dedup `(tk, att)` ตอนสร้าง `pending` และไม่เช็กซ้ำใน `write_lock`
- **แนวทางแก้:** ย้าย `_ensure_slot_server` เข้า `try:`, เพิ่ม retry 2–3× สำหรับ `JSONDecodeError`/empty JSON พร้อม restart slot, dedup `(tk, att)` ใน `pending` + guard ใน `write_lock`, บันทึก error ลง `stage3_errors.jsonl`, เพิ่ม low-concurrency recovery pass, และคืน exit code `2` ถ้า `errors_this_pass > 0`

#### `[BLOCKER A3]` Template tag (`<tool_call>`) และ Stage-2 Prompt Echo ใน `retry2_outputs.jsonl` หลุดรอด `gates.py`
- **ตำแหน่ง:** `scripts/v5_distill/gates.py:51-57, 315-397`, `scripts/llama_stage2_batch.py:51-62`
- **ผลกระทบ:** `gates.py` ไม่ตรวจ `<tool_call>`, `</tool_call>`, `<think>`, `</think>`, `<|...|>` และหัวข้อ retry prompt หากหลุดผ่าน Stage 3B เข้าไป `03_filter_rebalance.py:525` (`TEMPLATE_TAG_RE`) จะแปลงเป็น `<tool_call >` แล้วตีตกเป็น `failed="template_tag"` (`train=False`) โดยทิ้ง tag พังไว้ใน context
- **หลักฐาน (พบจริงใน `retry2_outputs.jsonl`):**
  - `2` เทิร์นไทยที่เนื้อหาสะอาดแต่ลงท้ายด้วย `<tool_call>` เกินมา (`ad6a9f3a7e9b11d7::m173::46b9539ca166`, `323ff4fdff6ea7df::m986::c1e5b78b4323`)
  - `4` เทิร์นที่หลุด echo ข้อความจาก Stage-2 retry prompt (`323ff4fdff6ea7df::m1789` มี `### Engineering Foundation`, `### Revision Required`, `` `<think>` ``; `b4bb77a96ddd1600::m31` มี `Required points (all must be covered):`; `7cc05c4457011774::m1` มี `"The draft failed review..."`; `37ec9abac57f6811::m1` มี `"The gate failed on raw overlap..."`) — **`0 / 4` โดน `META_LEAK_RE` จับ**
- **แนวทางแก้:** ตัด trailing `<tool_call>` ใน `clean_generated_thinking` และ pre-clean ของ `verify_stage2_batch` (กู้ 2 เทิร์นไทยสะอาดทันที); เพิ่ม `TEMPLATE_TAG_RE` + retry-prompt echo patterns + `<EMAIL>`/`[REDACTED]` เข้า `gates.py:run_tier1_gates`

#### `[MAJOR A4]` เกณฑ์ `too_short` (`0.50 * len(ref)`) ตัดทิ้งงาน Retry #2 ที่ดีไปฟรีๆ `480+` เทิร์น
- **ตำแหน่ง:** `scripts/v5_distill/gates.py:324-332, 353-358`
- **หลักฐาน:** ใน `retry2_outputs.jsonl` เกิด `too_short -> too_short` ถึง `569` เทิร์น (`all_train`) และวงจรสลับ `too_short <-> verbatim_copy` `136` เทิร์น โดย `480 / 673` เทิร์น `too_short` ยาว `>= 400` chars (`188` เทิร์นยาว `>= 800` chars เช่น `1,351` chars แพ้ Stage 1 ที่ยาว `2,892` chars)
- **แนวทางแก้:** Cap `min_chars` ที่ `min(350, int(0.50 * len(ref)))` (คง floor `45`/`80` เดิมไว้) แล้วให้ Stage 3B `premise_coverage == 3` เป็นตัวตัดสินความครบถ้วนจริง

#### `[MAJOR A5]` Telemetry `summary.json` รายงาน `1.0` ผิดจริง, `OpenCodeServeClient` เมิน `temperature`/`json_schema`, และ `06` แตกบน Unicode `\u2028`
- **ตำแหน่ง:** `scripts/v5_distill/pipeline.py:1143-1186`, `scripts/v5_distill/providers.py:837-843`, `scripts/06_guided_thinking_rewrite.py:191, 212`
- **หลักฐาน:** (1) `all_train/summary.json` และ `v5_1_opus55/summary.json` รายงาน `"pass_at_1_rate": 1.0` ทั้งที่ค่าจริงคือ `40.6%` และ `66.1%` เพราะไม่นับคิว retry ในตัวหาร; (2) `providers.py:837-843` ไม่ส่ง `temperature=0.1`/`max_tokens`/`json_schema` ไปให้ `opencode serve`; (3) `06:191,212` ใช้ `.splitlines()` ซึ่งแตก `JSONDecodeError` บน `\u2028` ที่พบจริงใน `all_train/stage2_retry_batch_input.jsonl`
- **แนวทางแก้:** ใช้ `attempted = len({r["turn_key"] for r in attempts})` เป็นตัวหารใน `summary.json` + รายงาน `in_retry_queue`; ครอบ parse-retry ใน Judge/LangReview; เปลี่ยน `06:191,212` มาใช้ `_load_jsonl()`

---

### Phase B — ต้องแก้ก่อนรัน `apply` และ `03_filter_rebalance.py` สร้าง `data/processed_r2g_v5`

#### `[BLOCKER B1]` `03_filter_rebalance.py` (`_shortened`) ล้าง `<think>` ประวัติเป็น `""` (`<think></think>`) ทำลาย `v5` `64.4%` และสร้างโซ่ว่างบน `90.1%` ของข้อมูล (`vLLM #72149`)
- **ตำแหน่ง:** `scripts/03_filter_rebalance.py:490-491, 687, 725` (`_shortened`, `_call_that_showed`)
- **ผลกระทบ:** ทุกเทิร์นประวัติใน resumed window ที่ `len(reasoning_content) > 400` ถูกตั้งค่าเป็น `""` → `chat_template.jinja:178-184` render เป็น `<think></think>` ตรงตามเงื่อนไขที่กระตุ้นให้ `Qwen4-35B-A3B` ข้ามการคิด (`P(</think>)` พุ่งจาก `0.04%` เป็น `33–59%`)
- **หลักฐาน (จำลอง `03.build_examples()` จริง):**
  - ใน `data/processed_r2g_v4/train.jsonl` (`effort != "off"`): **`528 / 586` (`90.1%`)** ตัวอย่างมี `<think></think>` ว่างคั่นก่อนเทิร์นที่เทรน (`5,690` เทิร์นว่าง vs `4,764` ไม่ว่าง; ติดกันสูงสุด **`39` เทิร์น**) และ `val.jsonl` มี `111 / 119` (`93.3%`)
  - ใน top-15 `all_train` sessions หลัง `apply`: `_shortened()` ล้าง `v5` rewrites ทิ้งถึง **`3,797 / 5,893` (`64.4%`)**
  - แม้จำลอง `v5.1` ผ่าน **100% (`654/654`)**: `_shortened()` ก็ยังล้าง `reasoning_content` ไป **`279–565`** จุด ทำให้ **`69–82%`** ของตัวอย่าง `v5.1` ยังมีโซ่ `<think></think>` ว่าง
- **แนวทางแก้:** เปลี่ยน `_shortened()` จาก `{"reasoning_content": ""}` เป็นการตัดสั้นที่คงเนื้อหาไม่ว่าง (เช่น `_cut_middle(rc, limit)` หรือประโยคต้น+ท้ายไม่เกิน `limit`) และหยุดล้าง `reasoning_content` ใน `_call_that_showed()`

#### `[BLOCKER B2]` `03_filter_rebalance.py` นับ token ภาพขาด `+1` token/รูป (`+6` ที่ 6 รูป) เสี่ยงชน hard assert `32,768` ใน `run_lora.py:106`
- **ตำแหน่ง:** `scripts/03_filter_rebalance.py:1538` (`qwen4_counter`) และ `:592` (`_picture_sizes`) เทียบกับ `train/chat_mask.py:213` (`encode`)
- **ผลกระทบ:** `v5` ทำให้ session หนาแน่นยาวขึ้นมาก (`323ff4fdff6ea7df` `+98.1%`, `ad6a9f3a7e9b11d7` `+517.3%`) จึงมีตัวอย่างที่ถูก pack ชิดขอบ `32,757–32,768` ตัวอย่างที่มี 6 ภาพและ `meta ∈ [32763, 32768]` จะทะลุ `32,768` ใน `chat_mask.encode()` แล้วพังตอนโหลด dataset บน H100
- **หลักฐาน:** `qwen4_counter` render `<|im_start|>tool\n\n<|im_end|>\n` (`\n\n` รวมเป็น 1 BPE token) แล้วบวก `picture_pads + 2` ส่วน `chat_mask.encode()` แทรก `<|vision_start|><|image_pad|><|vision_end|>` คั่นกลางทำให้ `\n` แยกเป็น 2 tokens (`+1` token/รูป) — ยืนยันแล้วบน **`315` ตัวอย่างใน `v4/train.jsonl`** และ **`60` ตัวอย่างใน `v4/val.jsonl`** (`enc - meta` = `+1` ถึง `+6`)
- **แนวทางแก้:** ส่ง `[chat_mask.with_picture_blocks(m) for m in messages]` เข้า `tok.apply_chat_template` ใน `qwen4_counter` และแก้ `_picture_sizes` จาก `picture_pads(w, h) + 2` เป็น `picture_pads(w, h) - 1` จากนั้นยืนยัน `enc == meta` 100% ผ่าน `train/check_dataset.py`

#### `[BLOCKER B3]` `apply` ปล่อย session `v5.1` ที่มีช่องโหว่ `<think></think>` ปนกลางทาง + `03` แอบลบ/ฆ่า `13+` เทิร์นที่ผ่าน Stage 3B แล้ว
- **ตำแหน่ง:** `scripts/v5_distill/pipeline.py:1244-1260`, `scripts/03_filter_rebalance.py:239, 425, 536, 766`, `train/check_dataset.py:55`
- **ผลกระทบ & หลักฐาน:**
  1. `v5_1_opus55` ต้นฉบับไม่มี thinking เลย; เทิร์นที่ไม่ผ่าน Stage 2 + `40` เทิร์นที่ unqueued (`SubagentHandback`, `ToolSearch`, `SendMessage`, `Monitor`, polling `Bash`, short replies) ถูกปล่อยเป็น `""` ทำให้ `23/23` ตัวอย่าง (`100%`) มี `<think></think>` โหว่ และทำให้ `_worth_their_size()` ทิ้งตัวอย่าง `v5.1` ไปถึง `36–47%` (ทั้งที่ `v5.1` มี `Edit` `200` ครั้ง — มากกว่า `all_train` `193` session รวมกันที่มี `Edit` แค่ `184` ครั้ง!)
  2. `03:239/536` (`should_drop_thai_prose`) ล้าง `reasoning_content = ""` บน **`6` เทิร์น `v5.1` ที่ผ่านแล้ว** (และ `4` เทิร์น Retry #2) แค่เพราะ thinking ภาษาอังกฤษยกข้อความภาษาไทยจาก README มาอ้างอิงสั้นๆ (`'คืออะไร'`, `'ผลบน build อื่น:'`)
  3. `03:766` (`has_cjk_leakage`) เช็กเทียบแค่ `last_user` ซึ่งมักเป็น `[Image: original ...]` ทำให้ฆ่า **`6` เทิร์น `all_train` ญี่ปุ่นที่ตั้งใจ** (`桜の塔`, `湯`, `軒`, `水琴`) เป็น `failed="policy"`
  4. `train/check_dataset.py:55` ตรวจเฉพาะ `m.get("train")` จึงตาบอดต่อ `<think></think>` ว่างบนเทิร์น `train=False`
- **แนวทางแก้:**
  1. ใน `apply`: เพิ่ม session completeness policy สำหรับ zero-think backfill (`v5.1`) — session ที่ผ่าน Stage 2 `>= 85%` ให้เติมเทิร์นที่ตกด้วย Stage 1 ที่ผ่าน Causal Auditor แล้ว (หรือไม่ก็ข้ามทั้ง session หากต่ำกว่าเกณฑ์) เพื่อไม่ให้เกิดฟันหลอ `<think></think>`
  2. ใน `03:536` ยกเว้นคำไทยสั้นๆ ใน thinking ภาษาอังกฤษที่ผ่าน `v5` (เช่น drop เฉพาะเมื่ออักษรไทย > 20%) และใน `03:766` ข้าม `[Image: ...]` โดยเทียบกับ opening user prompt ด้วย
  3. เพิ่ม invariant check ใน `train/check_dataset.py` ตรวจ empty `<think></think>` บนเทิร์น `train=False` ภายในตัวอย่าง `effort != "off"`

#### `[MAJOR B4]` `val.jsonl` ปนเปื้อน, `session_id` ชนกัน 29 IDs, `<EMAIL>`/`[REDACTED]` โดน `failed="masked"`, และคีย์ `v5_*` รั่วแบบไม่ถูกใช้งาน
- **ตำแหน่ง:** `scripts/03_filter_rebalance.py:406, 827, 972, 1357-1373`, `scripts/v5_distill/extractor.py:49-61`, `scripts/v5_distill/pipeline.py:1244-1267`
- **หลักฐาน:**
  1. `v5.1` session `f7f53e3c00ec56a4` (`41` เทิร์น) + `3` `all_train` `unused_in_v4` sessions hash เข้า `val.jsonl` ของ `03` ทำให้เทียบ `val_loss` กับ `v4` ไม่ตรงกัน
  2. `compute_session_id` hash แค่ `messages[0]["content"]` ทำให้ `29` IDs (`77` sessions) ชนกัน (เช่น `ad6a9f3a7e9b11d7` ยุบ 4 session คนละเรื่องให้อยู่ใต้โควต้า `max_examples_per_session: 10` เดียวกัน และ `e63ca09beac951cf::m1` ชน 2 บรรทัดตอน `apply`)
  3. `all_accepted` มี `<EMAIL>` `1` จุด, `retry2` มี `[REDACTED]` `2` จุด + `private_names.txt` `5` จุด — `03` แทนที่ `<WORKSPACE>`/`<REPO>`/`private_names` ได้ แต่ไม่แทน `<EMAIL>`/`[REDACTED]` จึงตีตกเป็น `failed="masked"`
  4. `v5_score`, `v5_sft_weight`, `v5_source` ถูกเขียนลง `train.jsonl` โดยไม่มีโค้ดไหนอ่าน และ `03:972` ไม่ได้ pop ออก
- **แนวทางแก้:** เพิ่ม `--freeze-val-from data/processed_r2g_v4/val.jsonl` ใน `03`; ตรวจ `session_line`/action ใน `apply`; ปรับ session key ใน `03:827` ให้ใช้ substantive user message แรก + metadata session id; แทนที่ `<EMAIL>`/`[REDACTED]` ใน `_pseudonyms` (และดักใน `gates.py`); pop `v5_score`/`v5_sft_weight`/`v5_source` ใน `03:972`

---

### Phase C — ต้องแก้ก่อนเช่า RunPod H100 NVL (`train/`)

#### `[BLOCKER C1]` `InOrder.compute_loss` จะ OOM แน่นอนตั้งแต่ Step 1 (`~138 GiB > 93.1 GiB`) + ดันน้ำหนักเทิร์น `off` สั้นๆ ขึ้น `300×`
- **ตำแหน่ง:** `train/run_lora.py:236-262`
- **ผลกระทบ:**
  1. **OOM 100% ที่ Step 1:** `weighted()` จัด 4 ตัวอย่างยาวสุด (`32,768` tokens) ลง Step 1; การ `pop("labels")` ก่อน `model(**inputs)` ทำให้ Unsloth (`unsloth_zoo/compiler.py:3565`) เลิกใช้ `fused_linear_cross_entropy` แล้วคำนวณ `outputs.logits` เต็ม `[1, 32768, 248320]` (`bf16` `15.16 GiB` + `contiguous` `15.16 GiB` + `.float()` `30.31 GiB` + `F.cross_entropy` saved FP32 `log_softmax` `30.31 GiB` = **`90.94 GiB`**) บวก base+activations จาก `r2g_v4_h100nvl/run.log` (`47.83 GiB`, ท้ายรัน `76.03 GiB`) = **`~138.8 GiB > 93.09 GiB` H100 NVL**
  2. **GA Distortion `300×`:** การตั้ง `self.model_accepts_loss_kwargs = False` แล้วหารด้วย `active.sum()` ต่อ microbatch เปลี่ยนการรวม gradient จาก **token-mean (`v4`)** เป็น **example-mean (`v5`)** ทำให้ตัวอย่าง `effort=="off"` สั้น 20 tokens (~65% ของชุดเทรน) ได้น้ำหนัก gradient ต่อ token สูงกว่า agentic session 6,000 tokens ถึง **`~300×`**
- **แนวทางแก้:**
  1. ดึง `hidden_states` (`[1, S, 2048]` = `128 MiB`) ผ่าน scoped `UNSLOTH_RETURN_HIDDEN_STATES=1` (พร้อมตรวจ shape / fallback `base.model(..., use_cache=False)[0]`), คัดเฉพาะ active rows `mask = shift_labels != IGNORE`, แล้วคำนวณ `lm_head` + FP32 weighted CE ใน chunk ละ `1024` tokens ภายใต้ `torch.utils.checkpoint.checkpoint(..., use_reentrant=False)` (**peak ~2.4 GiB**)
  2. คง `self.model_accepts_loss_kwargs = True` + ตั้ง `self.loss_is_scaled_for_ga = True` และหาร `(per_tok * active).sum()` ด้วย `num_items_in_batch` (fallback `active.sum()` เฉพาะตอน eval ที่ `num_items_in_batch is None`) ให้ตรงสูตร SAD (`arXiv:2505.13820`) และเทียบ `v4` ได้ตรง

#### `[BLOCKER C2]` แพตช์ FP32 MoE Router (`HF #169`) ไม่ทำงานเลย `0/40` ชั้น, จะพังถ้า match, และโดน AMP `bf16` ปัดกลับ
- **ตำแหน่ง:** `train/run_lora.py:168-184`
- **หลักฐาน (ตรวจจริงบน `transformers v5.27.0` + PyTorch 2.14):**
  1. `modeling_qwen4_moe.py:707-740`: `mlp.gate` เป็นคลาส `Qwen4MoeTextTopKRouter(nn.Module)` **ไม่ใช่ `torch.nn.Linear`** → `isinstance(mod, torch.nn.Linear)` match **`0/40` ชั้น** (`router_fp32_layers == 0`)
  2. `Qwen4MoeTextTopKRouter` ไม่มี `.bias` และ `Qwen4MoeTextSparseMoeBlock.forward` unpack เป็น **3-tuple** `_, routing_weights, selected_experts = self.gate(...)` → ถ้าลบ `isinstance` จะ crash ทันที
  3. ทดสอบจริงใน PyTorch 2.14: ภายใต้ `torch.amp.autocast(..., dtype=torch.bfloat16)`, `F.linear(x.float(), w.float())` **ถูก downcast กลับเป็น `torch.bfloat16` เงียบๆ** ต้องครอบ `with torch.amp.autocast(device_type=x.device.type, enabled=False):` เท่านั้น
- **แนวทางแก้:** Patch `Qwen4MoeTextTopKRouter.forward` ที่ระดับคลาส (ไม่สร้าง 40 closure เพื่อรักษา `_block_compile` graph sharing ของ Unsloth) ภายใต้ `autocast(enabled=False)` คำนวณ `F.linear` → `F.softmax(..., dtype=torch.float32)` → `torch.topk` → normalize ใน `float32`, คืน `(router_logits, router_top_value.to(hidden_states.dtype), router_indices)`, และ **`assert router_fp32_layers == 40`**

#### `[BLOCKER C3]` `train/setup_vm.sh:36` hardcode `allow_patterns="v4/*"` + ติดตั้ง `triton` ทับของ container
- **ตำแหน่ง:** `train/setup_vm.sh:22-36`
- **ผลกระทบ:** เปิดเครื่อง H100 NVL ด้วย `DATA_REPO` จะไม่โหลด `v5/*` (โหลด `v4/*` เก่าหรือหาไฟล์ไม่เจอหลังเสียเวลาโหลดโมเดล 42 GiB ไปแล้ว 9 นาที); `pip install triton` อาจทำ `torch.compile` พังกับ `torch 2.8.0+cu129`; `unsloth` HEAD ไม่ได้ pin; และไม่ได้เปิด `HF_HUB_ENABLE_HF_TRANSFER=1`
- **แนวทางแก้:** ใช้ `DATA_SUBDIR=${DATA_SUBDIR:-v5}`, ตรวจ `train.jsonl` + `val.jsonl` ให้เจอจริงก่อนโหลดโมเดล 42 GiB, เอา `triton` ออกจาก `pip install`, รองรับ pin `UNSLOTH_REF`/`ZOO_REF`, ตรวจ `import` ก่อนโหลดโมเดล, และ export `HF_HUB_ENABLE_HF_TRANSFER=1`

#### `[MAJOR C4]` ช่องโหว่ Telemetry, Probe, และ Unit Tests ใน `train/`
1. **`eval_thinking_loss` โดน `effort=="off"` กลบ 51% (`train/chat_mask.py:75`, `train/run_lora.py:102`):** `focus(..., thinking_only=True)` ยังคง 2 token `[<think>, </think>]` ไว้บนแถว `effort=="off"` (`123/242` ใน `v4/val.jsonl`) ทำให้ `val_thinking` เฉลี่ยค่า loss ของ tag ว่างครึ่งหนึ่งของชุดตรวจ — **แก้:** ถ้า `body - i <= 2` ให้ mask เป็น `IGNORE` ทั้งเทิร์น และเพิ่ม 1 แถว `val_thinking` ใน `eval_probe`
2. **`module_dtypes` พลาด `self_attn.q_proj` และไม่ตรวจ `mlp.experts` (`train/run_lora.py:187-191`):** `layers.0` เป็น Gated DeltaNet (`linear_attention`) ไม่มี `self_attn` (QSA ชั้นแรกอยู่ที่ `layers.3`) — **แก้:** สแกนข้ามทุกเลเยอร์, unwrap `base_layer`, และเพิ่ม `mlp.experts`
3. **`seconds_per_token` / `--fit` วัด compile step 2 (`train/run_lora.py:281-283`):** `--max-steps 2` วัด step 2 ที่ยัง `torch.compile` อยู่ (`7.5×` ช้ากว่าจริง) — **แก้:** บันทึก `seconds_per_token` เฉพาะเมื่อ `not resume and len(step_ends) >= 4` (ข้าม 2 step แรก)
4. **`--deadline-min` ยังรัน `eval_after` + `eval_think_after` อีก ~5–6 นาที (`train/run_lora.py:222, 291-294`):** ข้าม eval หลังหยุดด้วย deadline เพื่อกัน pod เกินเวลา
5. **Unit Tests (`tests/test_chat_mask.py`, `tests/test_merge_lora_gguf.py`):** ยังไม่คลุม `run_lora.py`, router AMP, chunked SAD, `thinking_only` บน `off`, และ `test_merge_lora_gguf.py` ถูก skip ใน env ที่ไม่มี `gguf` — **แก้:** เพิ่ม CPU unit tests ปิดทุกจุด และทำ 5–10 prompt greedy top-1 parity check (`replay_unmerged.py` vs merged GGUF) ก่อนเสิร์ฟ `v5` จริง

---

## 4. ลำดับการดำเนินการและเกณฑ์ผ่าน (Go/No-Go Gate Checklist)

1. **Phase A (ก่อน Stage 3B Retry #2):**
   - [ ] แก้ `A1` (DPO negative filter), `A2` (Judge retry + error log + dedup + recovery), `A3` (strip `<tool_call>` + template-tag/echo gate), `A4` (`min_chars` cap `350`), `A5` (`summary.json` + `_load_jsonl`)
   - [ ] รัน `pytest tests/test_guided_thinking_rewrite.py` ผ่านครบ (รวม test ใหม่ของ A1–A4)
   - [ ] รัน Stage 3A/3B (`opencode-go/muse-ember-1.1`) บน `retry2_outputs.jsonl` (`2,614` เทิร์น) ให้ `errors == 0`
2. **Phase B (ก่อน build `data/processed_r2g_v5`):**
   - [ ] แก้ `B1` (`_shortened` ตัดสั้นไม่ว่าง), `B2` (`qwen4_counter` `with_picture_blocks` + `pads - 1`), `B3` (`v5.1` zero-gap policy + `03` Thai/CJK exemption + `check_dataset` empty-think check), `B4` (`--freeze-val-from`, session key, `<EMAIL>`/`[REDACTED]`, strip dead `v5_*`)
   - [ ] รัน `apply` → `03_filter_rebalance.py` → `train/check_dataset.py`
   - [ ] ยืนยัน **`0`** empty `<think></think>` ใน `effort != "off"`, **`enc == meta` 100%**, `val.jsonl` ตรงกับ `v4` 100%, และตรวจยอด `Edit` จาก `v5.1` ที่รอดเข้า `train.jsonl`
3. **Phase C (ก่อนเช่า RunPod H100 NVL):**
   - [ ] แก้ `C1` (chunked checkpointed SAD loss + `num_items_in_batch`), `C2` (`Qwen4MoeTextTopKRouter` class patch + `autocast(enabled=False)` + `assert == 40`), `C3` (`setup_vm.sh` `DATA_SUBDIR=v5` + clean deps), `C4` (`eval_thinking` skip `off`, `module_dtypes`, `seconds_per_token`, CPU tests)
   - [ ] รัน `pytest` ทุกชุดผ่านครบ
   - [ ] รัน 2-step probe บน H100 NVL ด้วย `--reason-weight 0.7 --act-weight 1.0 --max-tokens 32768 --verify-export` ยืนยัน `router_fp32_layers == 40`, `peak_gb << 93`, `eval_thinking` ไม่ปน `off` → จึงเริ่มเทรน `v5` เต็มรอบ
