# Code review + scrutinize — v5/v5.1 จากการสร้าง dataset ทดลองจริง

- **วันที่:** 2026-12-28
- **สถานะเอกสาร:** `SNAPSHOT`
- **ขอบเขต:** งาน v5/v5.1 ที่ยังไม่ commit ใน working tree (บน `674678a`): `scripts/06_guided_thinking_rewrite.py`, `scripts/v5_distill/`, `scripts/llama_stage2_batch.py`, `scripts/colab_stage2_launcher.sh`, diff ของ `train/run_lora.py` + `train/chat_mask.py`, และผลใน `data/interim/guided_thinking_v5/`
- **เอกสารอ้างอิง:** [แผน v5](../superpowers/plans/2026-12-27-v5-guided-self-distillation-plan.md), [แผน v5.1](../superpowers/plans/2026-12-28-v5.1-opus55-long-horizon-backfill-draft.md), [PRD v5](../superpowers/specs/2026-12-27-v5-autonomous-guided-distillation-prd.md), [run record v4](2026-12-27-round-2g-run-h100-nvl.md)
- **รายงานคู่กัน:** [v5.1 code review + scrutinize](2026-12-28-v5.1-code-review-scrutinize.md), [v5 pre-train scrutinize audit](2026-12-28-v5-pre-train-scrutinize-audit.md) — เขียนโดย agent อีกสองตัวในวันเดียวกัน
- **Verdict:** **REWORK** — ยังไม่ควรจ่ายค่าเทรน

> **สรุปหนึ่งย่อหน้า:** ฉบับนี้ต่างจากอีกสองฉบับตรงที่ลองรัน `apply` → `03_filter_rebalance.py` → `train.check_dataset` จริงกับ accepted ที่มีอยู่ (2,068 turn) ลงโฟลเดอร์ชั่วคราวนอก repo ผลคือท่อข้อมูลเดินได้จนจบและ split ไม่รั่ว แต่ dataset ที่ได้ยังเป็น thinking เดิม 55%, thinking สั้นถูกยืด 6.6 เท่า, และ `03` ลบ thinking ที่เขียนใหม่ออกจาก context มากกว่าเดิม ฝั่งเทรน loss แบบ SAD เสี่ยง OOM และย้ายน้ำหนักการเรียนไปที่ตัวอย่าง `off` ส่วนตัวแก้ router ไม่มีผลภายใต้ autocast

---

## 1. วิธีตรวจ

อ่านอย่างเดียว ไม่แก้ไฟล์ใน checkout ไม่เรียก Colab, RunPod หรือ API ที่เสียเงิน

- **Dry run:** `06_guided_thinking_rewrite.py apply` (input `full_normalized_v7_translated.jsonl` + `accepted.jsonl` ทั้งสองชุด) แล้ว `03_filter_rebalance.py` ด้วย input ชุดเดียวกับ build ของ v4 (แทนไฟล์แรกด้วยผลของ `apply`), `--workers 8`, ไม่ใช้ `--pool` ใช้เวลา 14 วินาที + 1,322 วินาที
- **ตรวจชุดทดลอง:** `python -m train.check_dataset data/interim/qwen4_tokenizer 32768 … --images data/interim/images_v7`
- **ฝั่งเทรน:** เรียก `chat_mask.encode` กับ tokenizer จริงบน val ของ v4 และ train ของชุดทดลอง, ทดสอบ autocast บน CPU (`torch 2.14.0`), อ่าน `Trainer` ของ `transformers 5.14.1` ที่ลงในเครื่อง (pod ใช้ 5.27.0)
- **Tests:** `python -m pytest tests/ -q` → `517 passed, 1 skipped`

สิ่งที่ **ไม่ได้ตรวจ:** ไม่ได้โหลดโมเดลจริง จึงไม่รู้ peak VRAM, ชนิดของชั้น `mlp.gate` และค่า `model_accepts_loss_kwargs` ของโมเดลจริง ไม่ได้ประเมินชั้นที่ซ่อนที่มาของ session จาก teacher (`blindness.py`) ว่าได้ผลแค่ไหน

---

## 2. ผลของชุดทดลอง เทียบ v4

| รายการ | v4 | ชุดทดลอง (accepted 2,068) |
|---|---:|---:|
| train / val (example) | 1,673 / 242 | 1,708 / 243 |
| token ของ train (`check_dataset`) | 13,525,190 | 14,349,812 |
| turn ที่สอน | 3,500 | 3,778 |
| turn ที่สอนและมี thinking | 2,413 | 2,690 |
| — เขียนใหม่ | 0 | 1,223 (ในนั้น v5.1 = 233) |
| — ยังเป็นของเดิม | 2,413 | 1,467 (55%) |
| median ความยาว thinking ที่สอน (ตัวอักษร) | 699 | 873 (เขียนใหม่ 960, ของเดิม 729) |
| ประโยคขึ้นต้น "I'm …ing" | 33% | ของเดิม 33%, เขียนใหม่ 3% |
| effort `low` / `high` / `xhigh` / `off` | 33 / 366 / 187 / 1,087 | 23 / 436 / 161 / 1,088 |
| turn ก่อนหน้าที่ thinking ว่าง (หลัง user ล่าสุด, ก่อน turn สุดท้ายที่สอน) | 4,617 / 6,662 (69%) | 5,667 / 7,157 (79%) |

- `apply` เขียนครบ: `turns_replaced` 2,068 จาก accepted 2,068 (`turns_backfilled` 432), แก้ 177 จาก 1,209 session
- `check_dataset` ผ่านที่ 32,768 token ทั้ง train และ val
- Split ไม่รั่ว: session ของ v4 val ที่หลุดเข้า train ของชุดทดลอง = 0, session ของ v4 train ที่หลุดเข้า val = 0

---

## 3. Scrutinize

**เป้าของงาน:** เขียน thinking ใหม่ด้วยเสียงของ Qwen เองแทน thinking แบบสรุปที่ขึ้นต้น "I'm …ing" ซ้ำๆ แล้วเทรนใหม่จาก base

**ทางที่เล็กกว่า:** เทรน v5 อย่างเดียว ไม่เปิด SAD (`--reason-weight` = `--act-weight`) และใส่ `--no-fp32-router` รอบนี้ ให้เหลือตัวแปรเดียวคือ dataset ผลจะอ่านได้ว่ามาจากอะไร

### BLOCKER 1 — loss แบบ SAD ใน `InOrder.compute_loss`

- **Finding:** `train/run_lora.py:243-262` เรียก `model(**inputs)` โดยไม่ส่ง label, ทำ `.float()` กับ logits ทั้งก้อน, และคืนค่าเฉลี่ยถ่วงน้ำหนักต่อ example (`run_lora.py:236-238` ตั้ง `model_accepts_loss_kwargs = False`)
- **Why it matters:** (ก) เสี่ยง OOM บนเครื่องเช่าตั้งแต่ example ยาวสุด ซึ่ง `weighted()` วางไว้ก้าวแรก (ข) ถ้า path เดิมของ v4 หาร loss ด้วยจำนวน token ของทั้งกลุ่ม accumulation สัดส่วนการเรียนจะย้ายจากตัวอย่างงานจริงไปที่ตัวอย่าง `off` สั้นๆ โดยไม่มีใครตั้งใจ
- **Evidence:** vocab 248,320 × 32,768 token = logits bf16 15.2 GiB และสำเนา float32 อีก 30.3 GiB ก่อนถึง `cross_entropy` ขณะที่ v4 peak 76.03 GiB จาก 93.6 GiB ในชุดทดลอง ตัวอย่าง `off` คือ 1,088 จาก 1,708 example (64%) แต่มี token ที่มี label 189,370 จาก 3,255,387 (5.8%, median 144 ต่อ example เทียบ `high` 2,558 และ `xhigh` 4,696) ส่วนที่ยังเป็นสมมติฐาน: peak จริงบนการ์ด และค่า `model_accepts_loss_kwargs` ของโมเดลจริงใน run v4
- **Suggested change:** รอบนี้ไม่เปิด SAD ถ้าจะเปิด ให้คิด `cross_entropy` เฉพาะตำแหน่งที่มี label ทีละช่วง, หารด้วย `num_items_in_batch` แบบ path เดิม, เพิ่ม test กับ tensor เล็ก, พิมพ์ `trainer.model_accepts_loss_kwargs` ลงรายงาน และรัน probe สองก้าวด้วย flag ชุดจริง

### BLOCKER 2 — dataset ยังเขียนใหม่ไม่ถึงครึ่ง และสองเสียงปนกันใน example เดียว

- **Finding:** ด้วย accepted ปัจจุบัน thinking ที่สอน 1,467 จาก 2,690 turn (55%) ยังเป็นของเดิม และ 441 จาก 620 example ที่มี thinking มีทั้งของเดิมและของใหม่ปนกัน
- **Why it matters:** ต้นเหตุที่ปิด #109 (ประโยค "I'm …ing" ซ้ำจาก thinking แบบสรุป) ยังอยู่ในครึ่งหนึ่งของสิ่งที่สอน เทรนตอนนี้คือจ่ายเพื่อวัดชุดที่รู้อยู่แล้วว่ายังไม่ใช่
- **Evidence:** ตารางข้อ 2; ประโยคขึ้นต้น "I'm …ing" ในส่วนของเดิม 6,884 จาก 20,608 (33%) ในส่วนเขียนใหม่ 190 จาก 7,095 (3%); output ของ retry 2,614 แถวยังไม่ผ่าน Stage 3 (`stage2_attempts.jsonl` มีแต่ `attempt` 1)
- **Suggested change:** ตรวจ retry ให้จบ (ดูข้อจำกัดของ `verify-stage2-batch` ในรายงานคู่กัน) แล้วรัน dry run นี้ซ้ำ ตั้งเกณฑ์เป็นตัวเลขก่อนจ่าย เช่น สัดส่วน turn ที่สอนและเขียนใหม่แล้ว และตัดสินใจให้ชัดว่า turn ที่ไม่ผ่านจะเป็น context อย่างเดียว, ใช้ fallback ของ Stage 1 (`--include-fallbacks`) หรือคง thinking เดิม

### MAJOR 1 — ตัวแก้ router (`--no-fp32-router` ปิดได้) ไม่มีผลภายใต้ autocast

- **Finding:** `run_lora.py:179-192` แทน `forward` ของ `mlp.gate` ด้วย `F.linear(x.float(), weight.float(), …)` โดยไม่ปิด autocast
- **Why it matters:** run เทรนด้วย `bf16=True` ผลลัพธ์จึงถูกปัดกลับเป็น bf16 ตัวแก้ไม่ได้ทำสิ่งที่ comment อ้าง และถ้าทำให้มันมีผลจริงก็จะเป็นตัวแปรที่สามในรอบเดียวกับ dataset และ SAD
- **Evidence:** ทดสอบบน CPU: นอก autocast ได้ `float32`, ใน `torch.autocast(dtype=bfloat16)` ได้ `bfloat16`, ปิด autocast รอบการเรียกได้ `float32` สมมติฐานที่ยังไม่ได้เช็ค: `isinstance(mod, torch.nn.Linear)` จับ `Linear4bit` ด้วย ถ้า gate ถูกบีบ 4-bit จะพังตอน forward แรก
- **Suggested change:** ใส่ `--no-fp32-router` ในรอบ v5 ถ้าจะใช้ภายหลัง ให้ปิด autocast รอบการเรียก, เช็คชนิดของชั้นแบบตรงตัว, assert จำนวนชั้นที่ถูกแทน และพิมพ์ dtype ของผลลัพธ์ใน probe

### MAJOR 2 — thinking สั้นถูกยืด และความยาวถูกรีดให้เท่ากัน

- **Finding:** rewrite ที่ accepted ยาวตาม Stage 1 ไม่ใช่ตามต้นฉบับ เพราะ Tier 1 บังคับขั้นต่ำ `max(80, 0.5·len(stage1))` (`scripts/v5_distill/gates.py:352-354`) และ Stage 1 ยาวราว 1,100–1,400 ตัวอักษรไม่ว่าต้นฉบับจะสั้นแค่ไหน
- **Why it matters:** สวนกับเป้า "คิดสั้นแล้วลงมือ" และทำให้ป้าย effort แบนลง เพราะ `effort_gears` (`configs/filter_rules.yaml:230-232`) ตั้ง effort จากความยาว thinking ที่ยาวสุดของ example
- **Evidence:** v5 accepted 1,636 turn แยกตามความยาวต้นฉบับ:

  | ต้นฉบับ (ตัวอักษร) | accepted / คิว | median ต้นฉบับ | Stage 1 | rewrite | เท่า |
  |---|---:|---:|---:|---:|---:|
  | 0–200 | 325 / 802 | 131 | 1,066 | 861 | 6.6 |
  | 200–500 | 410 / 868 | 314 | 1,090 | 856 | 2.7 |
  | 500–1,500 | 684 / 1,512 | 777 | 1,360 | 1,088 | 1.4 |
  | 1,500 ขึ้นไป | 217 / 846 | 2,703 | 2,437 | 1,847 | 0.7 |

  rewrite ยาวกว่าต้นฉบับ 1,326 จาก 1,636 turn และยาวเกินสองเท่า 740 turn ในชุดทดลอง `low` ลดจาก 33 เป็น 23 และ `xhigh` จาก 187 เป็น 161 ทั้งที่ยังเขียนใหม่แค่ 45%
- **Suggested change:** ก่อนยิง Stage 2 รอบถัดไป ผูกเพดานความยาวของ Stage 1 และขั้นต่ำของ Tier 1 กับความยาวต้นฉบับสำหรับ turn สั้น หรือคง thinking เดิมของ turn สั้นที่ไม่มีประโยค "I'm …ing" แล้ววัดการกระจายของ effort ซ้ำ

### MAJOR 3 — `03` ลบ thinking ที่เขียนใหม่ออกจาก context

- **Finding:** `_shortened` (`scripts/03_filter_rebalance.py:621-622`, เรียกที่ `:899` และ `:928`) ลบ thinking ของ turn เก่าทั้งก้อนเมื่อยาวเกิน `max_old_argument_chars: 400` (`configs/filter_rules.yaml:218`) rewrite ยาว median 960 จึงโดนลบเกือบหมด
- **Why it matters:** template เขียน turn พวกนี้เป็น `<think></think>` ตามด้วย tool call โมเดลจึงเห็นประวัติว่า "ไม่คิดแล้วเรียก tool" มากขึ้น ตรงข้ามกับที่ `docs/research/qwen4-35b-a3b-architecture-and-finetuning-notes.md:88` เขียนว่า "Zero empty … Active in `v5`"
- **Evidence:** turn ใน context ที่ยังมี thinking ลดจาก 2,351 (v4) เป็น 1,816 ทั้งที่ `apply` ไม่ได้ลบอะไร สัดส่วนว่างขึ้นจาก 69% เป็น 79% ตามตารางข้อ 2 และใน example ของ v5.1 คือ 194 จาก 275 (71%)
- **Suggested change:** แยกเพดานของ thinking ออกจากเพดานของ argument หรือตัดให้สั้นแทนการลบทั้งก้อน แล้วเพิ่มการนับ turn ว่างแบบนี้ใน manifest ของ `03`

### MAJOR 4 — `eval_thinking_loss` วัดผิดของ

- **Finding:** `rows(args.val, None, thinking_only=True)` (`run_lora.py:146`) เก็บทุก example ที่มี label อย่างน้อยหนึ่ง token ตัวอย่าง `off` มี label สอง token คือ `<think>` กับ `</think>` จึงไม่ถูกข้าม
- **Why it matters:** ค่าที่รายงานเป็นค่าเฉลี่ยต่อแถว ครึ่งหนึ่งของตัวเลขจึงเป็น loss ของการปิด thinking ทันที และ val ยังเป็น thinking เดิม ตัวเลขจึงให้รางวัลกับเสียงเก่า
- **Evidence:** val ของ v4: 242 จาก 242 แถวถูกเก็บ, `off` 123 แถวมี label รวม 246 token, หลัง `[::3]` เหลือ 81 แถว เป็น `off` 41 แถว; ใน val ของชุดทดลอง thinking ที่สอน 576 จาก 596 turn (97%) ยังเป็นของเดิม
- **Suggested change:** ข้ามแถวที่ effort เป็น `off`, รายงานแบบถ่วงตามจำนวน token, และทำ val ที่เขียนใหม่ด้วยท่อเดียวกันแยกเป็นอีกตัวเลขหนึ่ง

### MAJOR 5 — `eval_loss` ของ v5 เทียบกับ v4 ตรงๆ ไม่ได้ถ้าใช้ val ใหม่

- **Finding:** val ของชุดทดลองมี 243 example (v4 มี 242, มี session ใหม่ 2 ตัวและ turn ของ v5.1 ที่สอน 20 turn) และ `run_lora.py:145` หยิบ `sorted(...)[::3]`
- **Why it matters:** example ที่เพิ่มเข้ามาเลื่อนตำแหน่งของการหยิบทุกสามตัว ชุด 81 ตัวจึงไม่ใช่ชุดเดียวกับที่ให้ 1.4523 → 1.0664
- **Evidence:** จำนวน example และ session จาก dry run; split เองสะอาดตามข้อ 2
- **Suggested change:** ใช้ `--val data/processed_r2g_v4/val.jsonl` สำหรับตัวเลขเทียบกับ v4 (ปลอดภัย เพราะ session ของ v4 val ไม่อยู่ใน train ของชุดทดลอง) และรายงาน val ใหม่แยกต่างหาก

### MAJOR 6 — ชื่อที่ถูกแทนใน prompt หลุดเข้า thinking ที่ accepted

- **Finding:** Stage 2 เห็น context ที่ชื่อถูกแทนแล้ว จึงเขียนชื่อแทนนั้นลงใน thinking แต่ `apply` เขียน thinking กลับลง session ที่ action ยังใช้ชื่อจริง
- **Why it matters:** thinking บอก path หนึ่ง แล้ว tool call ถัดมาใช้อีก path หนึ่ง สอนให้พูดไม่ตรงกับที่ทำ
- **Evidence:** accepted 66 จาก 2,068 turn มีชื่อแทน และ 42 turn ขัดกับ session จริง (35 turn ขัดกับ action ของ turn นั้นเอง): `tmp/agent-work` 29, `.agent/` 11, `AGENT_CLI_ENV` 1, `AGENTS.md` 1
- **Suggested change:** แปลงชื่อกลับตอน `apply` ด้วยตารางเดียวกับที่ใช้แทน หรือให้ gate ปฏิเสธ thinking ที่มีชื่อแทนซึ่งไม่อยู่ใน session จริง

### MAJOR 7 — v5.1 ให้ผลน้อย และรอบเดียวแยกผลไม่ได้

- **Finding:** 13 session มี assistant turn 694, เข้าคิว 654 (มี 26 turn ที่ถูกข้ามอยู่กลาง session), accepted 432, เหลือเป็น turn ที่สอน 253 ใน 20 example จาก 12 session (train 19, val 1)
- **Why it matters:** 253 turn คือ 6.7% ของ turn ที่สอน ถ้าเทรนรวมกับ v5 แล้วผลเปลี่ยน จะบอกไม่ได้ว่ามาจากส่วนไหน และแผน v5.1 เองยังขอเทียบ v5 กับ v5.1
- **Evidence:** dry run; `v5_1_opus55/queue.jsonl`, `accepted.jsonl`
- **Suggested change:** เทรน v5 ก่อน แล้วค่อยตัดสินใจเรื่อง v5.1 เป็นชุดแยก

### NIT

- `summary.json` รายงาน `pass_at_1_rate` และ `pass_at_3_rate` เป็น 1.0 ทั้งที่ผ่านรอบแรกจริง 1,636 จาก 4,028 (40.6%) และ 432 จาก 654 (66.1%) เพราะตัวหารไม่นับ turn ที่รอ retry (`pipeline.py:1144-1145, 1190-1191`)
- key `v5_score`, `v5_sft_weight`, `v5_source` ไปถึง `train.jsonl` 3,951 ข้อความ ไม่มีอะไรอ่าน และ `check_dataset` ไม่ได้รับผลกระทบ ควรต่อให้ใช้จริงหรือตัดออกตอน `apply`
- `apply` ไม่เช็คว่า accepted ทุก key ถูกเขียน รอบนี้ครบ แต่ควร assert
- `compute_session_id` ใช้ข้อความแรกอย่างเดียว: 1,209 session มี id ต่างกัน 1,161 ตัว (29 id ถูกใช้ร่วมกันโดย 77 session) รอบนี้ไม่มี rewrite ลงผิด session แต่ key ของ v5.1 ลงท้ายด้วย hash ของข้อความว่างทุกตัว ความเสี่ยงจึงขึ้นกับ index อย่างเดียว
- Phase 0.2 ของแผน v5 (แก้ `PROGRESS_LINE_RE`) ยังไม่ทำ ผลจริงเล็ก: turn ที่สอนซึ่งมีบรรทัดสถานะลงท้ายด้วยจุดมี 10 ใน v4 และ 6 ในชุดทดลอง
- eval ชุดที่สองก่อนและหลังเทรนเพิ่มเวลาราว 3 นาที (eval หนึ่งรอบของ v4 ใช้ 94–98 วินาที)
- ไฟล์ batch ที่แพ็กไว้ส่งออกนอกเครื่อง (`stage2_batch_input.jsonl`, `retry2_raw.jsonl`) ไม่มีสตริงหน้าตาเหมือน key, ไม่มี `Bearer`, ไม่มี private key block และไม่มี path โฟลเดอร์ผู้ใช้จริง แต่มี GitHub handle ของผู้พัฒนาใน 883 จาก 4,682 แถว และ 553 แถวของไฟล์ retry

**Verdict: rework** — loss แบบ SAD ยังไม่เคยรันบนการ์ดจริงและเปลี่ยนสิ่งที่โมเดลเรียน ส่วน dataset ยังเป็นของเดิมครึ่งหนึ่ง

---

## 4. Standards

- **ไม่มี issue ของ v5/v5.1** — tracker ล่าสุดคือ #109 ขัดกับ gate "PRD → issues → PR" และงานทั้งหมดยังไม่ commit อยู่บน branch `diag/109-unmerged-adapter-replay` ซึ่งเป็นงานคนละเรื่อง
- **TDD ไม่ถึงจุดที่แพง** — `tests/test_chat_mask.py` ครอบ `segment_weights` และ `thinking_only` แต่ไม่มี test ของ `InOrder.compute_loss`, ของตัวแก้ router และขององค์ประกอบของ `val_thinking`
- **โค้ดที่ไม่ถูกใช้** — path ที่เรียก Claude CLI เป็น teacher ยังอยู่ใน `scripts/v5_distill/providers.py` (มี `test_claude_cli_blind_client_enforces_layer1_isolation_flags`) ทั้งที่ PRD ข้อ 2.2 บันทึกเองว่าถูก gateway บล็อก และ run จริงใช้ `opencode-go/deepseek-v4.1-flash` ควรลบออก
- **ผ่าน:** เอกสารอ้างอิงที่ยกมาถูกบันทึกใน `docs/research/references.md` ตามกฎของ repo

สรุปแกน Standards: 3 ข้อ หนักสุดคือโค้ดที่จะสร้าง dataset ยังไม่ผูกกับ commit และ issue ใด

## 5. Spec

- **Telemetry** — PRD ข้อ 6 ขอ `val_loss_thinking_raw`, `val_loss_thinking_guided`, `val_loss_by_slice`, `val_loss_multimodal`, `train_loss_thinking` และ `train_loss_action` โค้ดมีแค่ `eval_thinking_loss` ตัวเดียว และตัวนั้นมีปัญหาตาม MAJOR 4
- **Judge calibration** — PRD ข้อ 6 ขอ `calibration_audit.jsonl` ไม่มีไฟล์นี้ใน `all_train/` และ `v5_1_opus55/`
- **Go/No-Go ของ pilot** — เกณฑ์ `pass@3 >= 85%` อ่านจาก `summary.json` ไม่ได้ตาม NIT ข้อแรก
- **น้ำหนักตามคะแนน** — `sft_weight` ถูกเขียนลง session แต่ `03` และ `run_lora.py` ไม่อ่าน
- **Phase 0.2** — ยังไม่ทำ
- **ตัวเลขในแผน v5 ข้อ 8** — "code-drafting share 39% → 17%" และ "69% vs 67%" มาจากการวัดแบบหลวมที่ถูกถอนไปแล้ว (วิธีนั้นให้ 28% กับ thinking ของ Claude ที่ไม่มีโค้ดเลย) ตัวเลขที่วัดแบบเข้มคือ 1% กับ 1% ที่คำขอแรก ตัวเลขที่ยังยืนได้คือความยาว thinking ที่คำขอแรก median 1,277 → 401 ตัวอักษร
- **แผน v5.1** — หัวเอกสารบอกรวมเป็น batch เดียว แต่ข้อ 4 ยังขอเทียบ v5 กับ v5.1 แบบสองรอบ

สรุปแกน Spec: 7 ข้อ หนักสุดคือเกณฑ์ที่แผนใช้ตัดสินผลยังวัดไม่ได้

---

## 6. เทียบกับรายงานอีกสองฉบับ

**ตรงกันโดยตรวจแยกกัน:** loss แบบ SAD เสี่ยง OOM และเปลี่ยนน้ำหนักของตัวอย่าง `off`; ตัวแก้ router ถูกปัดกลับภายใต้ autocast; `_shortened` ลบ thinking ใน context; `eval_thinking` ไม่ข้าม `off`; อัตราผ่านใน `summary.json` อ่าน 1.0; key `v5_*` ไม่ถูกใช้; session id ซ้ำ 29 ตัว; รูปครบ; accepted ไม่มี fenced code

**ที่ฉบับนี้เพิ่ม:** ผลของการ build จริง (ข้อ 2), การยืด thinking สั้นและ effort ที่แบนลง (MAJOR 2), ชื่อแทนที่หลุดเข้า thinking (MAJOR 6), ตัวเลขผลได้ของ v5.1 หลังผ่าน `03` (MAJOR 7), และการเลื่อนของ `[::3]` เมื่อ val เปลี่ยน (MAJOR 5)

**ที่ตัวเลขต่างกัน:**

- ฉบับ pre-train audit ประมาณน้ำหนักของ turn `off` ขึ้น "300×" ฉบับนี้วัดรวมทั้งชุดได้ว่าส่วนแบ่งของตัวอย่าง `off` ขึ้นจาก 5.8% (ตาม token) เป็น 64% (ตาม example) ทั้งสองแบบขึ้นกับว่า path เดิมหารด้วยจำนวน token จริงหรือไม่
- ฉบับ v5.1 code review ระบุว่า gradient accumulation scaling ถูกต้อง ข้อนั้นจริงในแง่การหารด้วยจำนวนก้าว แต่ไม่ครอบการเปลี่ยนจากเฉลี่ยต่อ token เป็นเฉลี่ยต่อ example
- ฉบับ pre-train audit ตั้งเป้าให้ `val.jsonl` ตรงกับ v4 ทั้งหมด dry run นี้ได้ val 243 example ซึ่งไม่ตรง
- ฉบับ pre-train audit รายงานว่าตัวแก้ router จับได้ 0 จาก 40 ชั้น ฉบับนี้ยืนยันไม่ได้เพราะไม่ได้โหลดโมเดล

---

## 7. ตรวจแล้วผ่าน

- รูปที่ batch อ้างถึง 2,007 ชื่อ อยู่ในไฟล์ที่แพ็กครบทุกชื่อ และไม่มีแถวที่ prompt บอกว่าแนบรูปแต่ไม่มีรูป
- accepted ไม่มีข้อความ tool call ดิบ (แถวที่มีใน output รอบแรก 15 แถวถูกปฏิเสธหมด)
- output ที่ชนเพดาน token มี 8 จาก 4,682 แถว rewrite ที่ accepted แต่ไม่ลงท้ายด้วยเครื่องหมายวรรคตอน 61 turn เป็นประโยคภาษาไทยที่จบปกติ
- `focus(thinking_only=True)` เข้ารหัส val ของ v4 ครบ 242 แถวโดยไม่มี error และ `segment_weights` ให้ความยาวตรงกับ label ทุกแถวของตัวอย่าง train 140 แถวที่สุ่มมา
- `val` ปกติไม่มี `loss_weights` จึงยังเป็นตัววัดเดียวกับ v4 เมื่อใช้ไฟล์ val เดียวกัน

---

## 8. ก่อนเปิดเครื่องเช่า

- [ ] ตรวจ retry ให้จบ แล้วรัน `apply` → `03` → `train.check_dataset` ซ้ำ และเทียบตัวเลขกับข้อ 2
- [ ] ตัดสินใจเรื่อง turn ที่ไม่ผ่าน และเรื่องความยาวของ turn สั้น (MAJOR 2) ก่อนยิง Stage 2 รอบถัดไป
- [ ] แก้หรือเลี่ยง `_shortened` กับ thinking (MAJOR 3) แล้วนับ turn ว่างซ้ำ
- [ ] รัน probe สองก้าวด้วย flag ชุดจริง อ่าน peak, `module_dtypes`, `router_fp32_layers` และ `model_accepts_loss_kwargs` ก่อนปล่อยรอบเต็ม
- [ ] ใช้ val ของ v4 เป็นตัวเทียบ และ val ใหม่เป็นตัวเลขแยก
- [ ] เปิด issue ของ v5 และ commit โค้ดบน branch ของมันเองก่อน build ชุดจริง เพื่อให้ manifest ผูกกับ commit ได้

## 9. ข้อจำกัด

- ชุดทดลองสร้างจาก accepted ณ เวลา 15:35 ของ 2026-12-28 ตัวเลขข้อ 2 จะเปลี่ยนเมื่อ retry ถูกตรวจ
- dry run ไม่ใช้ `--pool` จำนวน example จึงอาจต่างจาก build จริงเล็กน้อย
- ทุกข้อที่เกี่ยวกับหน่วยความจำและชนิดของชั้นในโมเดลเป็นการคำนวณหรือสมมติฐาน ต้องยืนยันด้วย probe บนการ์ดจริง
- ชุดทดลองและสคริปต์ของ dry run อยู่ในโฟลเดอร์ scratch ของ session นอก repo ไม่ได้ commit
