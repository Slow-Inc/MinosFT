# ปรับ dataset v5 สำหรับนิสัยไม่มีประสิทธิภาพของ Qwen4-35B-A3B (2026-12-28)

> **Policy context (2026-12-29):** current Adaptive Thinking Tier/benchmark/Taste-SWE policy is [Adaptive Thinking Tier Policy](../research/adaptive-thinking-tier-policy.md) (task-demand T0–T3 per turn, effort as ceiling, benchmark logs as training data for weak areas, separate `swe_behavior`/`taste_frontend_3d` primary quotas, new external held-out eval). Measurements/findings below remain historical evidence where they predate this policy.


- **สถานะเอกสาร:** `SNAPSHOT`
- **วันที่:** 2026-12-28
- **ขอบเขต:** log ของ base `Qwen4-35B-A3B` ใน Deepseek Harness (10 session / 9 project ที่ยังอยู่ในโฟลเดอร์ `Deepseek Harness`), Claude log ทั้งเครื่อง, dataset `v4` / `v5` baseline / `v5` ที่ปรับแล้ว, prompts/gates/Judge ของ v5 และ `train/check_dataset.py`
- **หลักฐาน:** `data/analysis/qwen4_logs/qwen4_findings.md` (audit Qwen4), `data/analysis/claude_logs/claude_findings.md` (baseline Claude), [2026-12-28-qwen4-efficient-behavior-evidence.md](../research/2026-12-28-qwen4-efficient-behavior-evidence.md) (ตรวจข้อกล่าวอ้างจาก primary sources), [2026-12-24-base-qwen4-dsh-diagnosis.md](2026-12-24-base-qwen4-dsh-diagnosis.md) (diagnosis เดิม 3 session)
- **Implementation:** `configs/filter_rules_v5.yaml`, `scripts/03_filter_rebalance.py`, `scripts/v5_distill/prompts.py`, `scripts/v5_distill/gates.py`, `scripts/v5_distill/pipeline.py`, `train/check_dataset.py`, tests
- **Issue:** [#111](https://github.com/Slow-Inc/MinosFT/issues/111)
- **Dataset ที่สร้าง:** `data/processed_r2g_v5` (adjusted) และ `data/processed_r2g_v5_baseline` (baseline ex. tool comparisons; **ห้ามใช้เทรน**)

---

## สรุปสำหรับตัดสินใจ

Qwen4-35B-A3B ไม่ได้ "คิดยาวทุกครั้ง" — ค่ามัธยฐานของมันสั้น (594 ตัวอักษร) แต่ **หางยาวมาก**: 41 จาก 661 steps (6.2%) คิดเกิน 10,000 ตัวอักษร และกิน **57% ของ thinking ทั้งหมด**; 19 steps ที่ emit เกิน 10,000 output tokens กิน **37.2% ของ output tokens**; อีก 60 steps (9.1%) เป็น mental simulation / คิดocode ในหัวและกิน **60.1% ของ thinking** การวนซ้ำแบบ verbatim loop เองมีน้อย (3 restatement-loop steps) — ปัญหาหลักคือ **over-elaboration ที่ไม่ซ้ำกัน** (unique 4-gram 0.993–0.996) ซึ่งทำให้ n-gram/self-check gate เดิมจับไม่ได้ ต้องใช้ **ความยาวเทียบกับประเภท action** และ **งบ token ของ routine call** แทน

ฝั่ง dataset: baseline v5 (build ด้วย accepted 3,313 turn จาก 4,682 ที่ queue ไว้ และกฎเดิม) ยังสอน thinking เดิมของครู summarised อยู่ **44.5% ของ taught thinking turn**, และ **79% ของ thinking-mode examples (584/739) ยังมี `<think></think>` ว่างใน context** — ตรงกับกลไกที่ vLLM #72149 วัดไว้ (empty block ในประวัติทำให้ P(`</think>`) ของ step ถัดไปพุ่งขึ้นใน 6 จาก 8 การเปรียบเทียบ) พร้อมกับ `I'm …ing` narrator 21.4% ของ taught thinking turn

การปรับรอบนี้ทำ 3 ชั้น: **(1) prompt/gate/Judge** ให้ Stage 1–2 เขียน reasoning แบบ "ตัดสินใจแล้วทำ หยุดเมื่อ action ชัด" และจำกัด routine call; **(2) filter/data policy ใหม่** ใน `configs/filter_rules_v5.yaml`: สอนเฉพาะ thinking ที่ rewrite แล้วสำหรับครู summarised (`claude-opus-5-6`, `claude-fable-5-2`), ตัด turn ที่คิดเกิน 1,200 ตัวอักษรหน้าการอ่านแบบ read-only ออกจาก loss, เติม non-taught context turn ที่ thinking ว่างด้วยบรรทัด action-grounded สั้นที่สุด (masked จาก loss), และเลิก label thinking สั้นว่า `low` (สอนเป็น `high`); **(3) invariant** ใน `train/check_dataset.py --forbid-empty-thinking` ให้ตรวจว่าไม่มี `<think></think>` ว่างใน thinking-mode example

ผลหลัง build และ `check_dataset`: `train` **1,622** examples / `val` **137** examples (รวม **1,759**), **13,162,961 tokens** ตาม `check_dataset`; ใน 547 thinking-mode examples **ไม่มี `<think></think>` ว่างเลย (0)**; taught thinking 2,079 turn เป็น rewritten **1,791 (86.1%)** + original 288 (13.9%); 2,185 empty context turn ถูกเติมแบบ context-only (ไม่นับใน loss); ตัดออก 186 example ที่ไม่เหลือ taught thinking และ prune 6 example ที่เกิน 32,768 หลังนับ token จริง (5 train / 1 val)

---

## 1. ขอบเขตข้อมูลและวิธีวัด

### 1.1 Qwen4-35B-A3B ใน Deepseek Harness

- อ่าน `~/.dsh/sessions/*Qwen~00204~002035B~0020A3B-Deepseek~0020Harness-*/*/session.v4.jsonl.zstd` แล้วกรองจาก `session.cwd` ให้อยู่ใต้โฟลเดอร์ `D:\Github\Qwen 4 35B A3B\Deepseek Harness` **และ project folder ยังอยู่ในโฟลเดอร์นั้น**
- **เข้าเกณฑ์:** 10 session ที่มี assistant message / 9 project — Aether (2 session: 128 + 6 steps), Forma 59, Frontend 38, Japanese Voxel 2 72, Nocturne 68, Strata 72, Synapse 93, Voxel Pangoda 2 27, Voxel Pangoda 3 98; ruam **661 steps / 974 tool calls**
- **ตัดออก:** 2 session ที่ไม่มี assistant reply (Aether `fd1d…`, Voxel Pangoda 3 `8ee7196a…`); 15 session ของ project ที่ถูกย้ายออกไปแล้ว (`Google 1` 3, `Japanese Voxel 1` 2, `Voxel Pangoda 1` 10) และ 8 session ใน `Qwen 4 35B A3B v4` (อยู่นอก folder/นอกขอบเขต)
- นิยาม: `think_chars` = ความยาว reasoning part; `output_tokens` = `usage.outputTokens` จริง (รวม thinking + visible + tool args); `read_only` step = ทุก call อยู่ในกลุ่ม read/list/inspect; `mental_sim` = วลี in-head/simulate/hand-calc หรือ think ≥3,000 ตัวอักษรที่มี geometry/code/math signal; `paralysis` = think ≥3,000 และไม่มี write/verify; ดูนิยามเต็มใน `qwen4_findings.md` §2
- ข้อจำกัด: 10 session เป็น descriptive sample; heuristic เป็น approximation; ตัวเลข token ที่แยก reasoning/visible เป็นการประมาณตามสัดส่วนตัวอักษร; ไม่มี significance test

### 1.2 Claude baseline

ผลสแกน log ทั้งเครื่อง (`~/.claude/projects/*/*.jsonl`): 1,251 ไฟล์ JSONL (main 269 + subagent 982) ใน 194 project ที่มี log, 5.64 GB, 879,555 บรรทัด, ช่วง 2026-11-28→2026-12-28; หลัง dedup `message.id`: 146,817 raw assistant records → **70,245 steps**, 80,306 `tool_use` calls + 1,486 advisor `server_tool_use`, ~77.5M output tokens (full scan, no sampling)

> **ข้อจำกัดสำคัญ:** thinking ของ Fable 5.2 / Opus 5.6 ส่วนใหญ่เป็น `thinkingDisplay=summarized` (narrator "I'm …ing") ไม่ใช่ raw CoT; Opus 5.5 / Sonnet เป็น raw/updates แต่ thinking มักหายบ่อย (4.2% / 8.4% ของ steps) ตัวเลขความยาว thinking ของ Claude จึงเทียบกับ Qwen4 แบบตรงตัวไม่ได้ — ใช้เป็น **baseline ของพฤติกรรม action-first และ loop rate** มากกว่าความยาวดิบ

| model | steps | output tokens | output tok/step | steps ที่มี thinking | thinking chars | think chars/step | หมายเหตุ |
|---|---:|---:|---:|---:|---:|---:|---|
| Opus 5.5 | 50,795 | 38.0M | 748 | 4.2% | 0.37M | 7 | raw/updates; thinking หายเกือบทั้งหมด |
| Opus 5.6 | 12,778 | 27.3M | 2,136 | 36.2% | 7.23M | 566 | summarized ~86%; narrator "I'm …ing" 33% ของ first line |
| Fable 5.2 | 3,820 | 9.1M | 2,382 | 73.7% | 4.73M | 1,238 | summarized ~99%; narrator 50% |
| Sonnet 5.5 | 2,281 | 2.6M | 1,140 | 8.4% | 0.03M | 13 | raw/updates; sparse |
| Other | 291 | 0.5M | 1,718 | – | – | – | – |
| `<synthetic>` | 280 | – | – | – | – | – | placeholder records, not a model |

*(`output tok/step` และ `think chars/step` คำนวณจากยอดรวมหารด้วย steps; output tokens รวม tool arguments เช่น Bash script; thinking chars หารด้วยทุก step รวม step ที่ไม่มี thinking — ตัวเลขนี้ใช้เทียบระดับคำสั่ง ไม่ใช่ benchmark ของ model)*

- Fable 5.2 + Opus 5.6 thinking ~99% / ~86% เป็น `summarized`; Opus 5.5 + Sonnet เป็น raw/updates ที่ narrator 0–2% แต่ thinking ว่างเกือบทั้งหมด
- **Bash = 74.7% ของ tool calls**; 2,209 steps มี thinking มากกว่า 1 block (advisor flow)
- **การตีความสำหรับ dataset:** Claude log เป็นหลักฐานว่า teacher เขียน visible answer สั้นและใช้ tool เป็นหลัก — แต่ความยาว thinking ของ Claude เทียบดิบกับ Qwen4 ไม่ได้เพราะ summarized/sparse จึงใช้ตัวเลขนี้เป็นเหตุผลของ **rewrite-only policy** (summary `I'm …ing` ไม่ใช่ raw thinking และไม่ควรสอน) มากกว่าจะใช้เป็นตัวเลข loop rate ของ Claude; รายละเอียดต่อ step อยู่ใน `data/analysis/claude_logs/` (ดูหมายเหตุ §1 ว่าอะไรพร้อม/ไม่พร้อม)

### 1.3 Dataset และ pipeline ที่ตรวจ

- `data/processed_r2g_v4`: **1,915 examples**, 4,199 taught turn, 2,989 taught thinking turn; **0 rewritten**; empty-thinking context 7,021 turn / 639 examples (90.6% ของ 705 thinking-mode examples); thinking chars p50 683 / p90 3,394 / p99 17,567 / max 66,533; `I'm …ing` 49.5% ของ taught thinking turn — นี่คือ set ที่เทรน v4 แล้ว
- `data/processed_r2g_v5_baseline` (สร้างวันนี้ด้วย `apply` accepted ปัจจุบัน 3,313 turn + `03` กฎเดิม): 1,951 examples, 4,537 taught turn, taught thinking 3,325 (rewritten 1,846 = 55.5%, original 1,479 = 44.5%); mixed voices 316 examples; empty context 2,682 turn / 584 examples (79% ของ 739 thinking-mode examples); thinking p50 898 / p90 2,517 / p99 15,745 / max 52,424; `I'm …ing` 21.4%; effort off 1,212, high 535, xhigh 174, low 30
- `accepted` ปัจจุบัน: all_train 2,740/4,028 + v5_1_opus55 573/654 = **3,313**; `apply` แทน 3,196 turn (118 ถูกข้ามเพราะ rewrite เอ่ยชื่อที่ session จริงไม่มี, 1 ถูกใช้ซ้ำกับ 2 session ที่เปิดข้อความเดียวกัน); queue ที่ยังไม่ถูก accepted 1,369 turn ยังเป็น context only ใน build นี้

---

## 2. สิ่งที่ฐาน Qwen4 ทำจริงใน 10 session

ตัวเลขหลักจาก `qwen4_findings.md` (sanitized; ไม่มี raw log ในรายงานนี้):

- **ปริมาตร:** 661 steps, 974 tool calls, **1,129,455 output tokens**, **2,144,398 thinking chars**, 71,884 visible chars → **thinking:visible = 29.83×**; context tokens สะสม 103,197,297; active 11.04 h, generation 4.16 h, tool 40.8 min
- **หางความยาว:** output tokens ต่อ step mean 1,709 / median 556 / p90 3,636 / p95 5,586 / max 52,410; 221 steps (33%) emit ≥1k, 19 (2.9%) ≥10k, 4 ≥30k — 4 step หลังกิน 15.8% ของ output tokens. thinking chars ต่อ step mean 3,244 / median 594 / p90 6,735 / p95 13,208 / max 137,421; 41 steps (6.2%) ≥10k กิน 57.0% ของ thinking; 10 steps ≥30k กิน 32.6%
- **4 steps ที่แพงที่สุด** เป็น "คิดทั้ง แอป/ฉากในหัวแล้วเขียนรวดเดียว": Japanese Voxel 2 T1S2 47,883 output tok (`todo_write` อย่างเดียว), Frontend T1S2 45,884, Voxel Pangoda 3 T1S2 52,410, Voxel Pangoda 2 T1S2 32,105 — ทั้ง 4 อยู่ในกลุ่ม 30k/4 steps
- **Mental simulation:** 60 steps (9.1%) / **1,287,942 think chars = 60.1%** ของ thinking ทั้งหมด; 17 step มีวลี in-head/simulate ชัดเจน; 10 step เป็น read-only/no-tool
- **Analysis paralysis:** 26 steps think ≥3k และไม่มี write/verify กิน 347,694 chars (16.2%); Japanese Voxel 2 เป็น 51.2% ของ thinking ใน session; 103 read-only steps กิน 182,358 chars (8.5%)
- **เดา/ถาม/ตรวจซ้ำ:** 6,419 `?` (2.99/1k think chars), 1,618 conjecture markers (0.75/1k), self-check 1,956 (0.912/1k; p95 4.0/1k, max 14.93/1k); 56 steps (8.5%) conjecture-dense/no read-verify กิน 48.4% ของ think chars; `let me just` 8 ครั้ง, `stop guessing` 2, `stop thinking` 0 — รู้ตัวแต่ไม่เปลี่ยนพฤติกรรม
- **วนซ้ำจริงๆ น้อย แต่ failures จาก schema เยอะ:** repeated identical tool call 30/974 (3.1%) ส่วนใหญ่เป็น verify rerun; restatement-loop 3 step; แต่ **99/974 tool results ล้มเหลว (10.2%)**: invalid args 20 (boolean-type 15; `run_in_background` 13, `todos[i].active` 5, `keepVisible` 1, `wait` 1), **16 calls ใส่ string boolean `"True"`/`"true"`**, 12 failed call ถูก retry ด้วย args เดิมภายใน 6 call, 3 immediate identical retry; browser API misuse 8 + tab error 17 + timeout 3; malformed JSON args 0
- **อ้างผลโดยไม่ตรวจ:** 14 claims ใน final reply → supported 11, partial 2, unsupported 1 (VP2 "no console errors" หลัง console capture ล้ม 3 ครั้ง), omitted failed check 1 (Aether sticky panel top = −70)
- **ภาษาและ context:** 4 Thai reply, corrupt 1 (VP3 T2S52 มี `アズマヤ`, `掷铜钱`, `堆`, `khốisolid`); Aether Q&A 3 reply ไทยสะอาด; context สูงสุด 319,063 tokens (31.9% ของ 1M) ไม่มี context-limit failure; drift ที่เห็นเป็น file-state/path slip ไม่ใช่ลืม user constraint ระดับบน
- **จุดแข็งที่ต้องรักษา:** 168 browse calls, 62 `read_image`, 25 read/grep/glob; **119 write→verify ภายใน 2 steps (93 สำเร็จ)**, 19 failed→fixed loops, 206 self-correction steps; สร้าง/แก้หน้าเว็บจากภาพได้จริง (JP2, Strata 12/14→14/14, Nocturne, Synapse, Frontend, Aether Q&A)

**ข้อสรุปเชิงออกแบบ:** failure หลักคือ **budgeting (คิดเกินก่อนลงมือ) + trust calibration (อ้างผลที่ยังไม่ผ่าน) + schema emission (string boolean) + state tracking** ไม่ใช่ "ใช้ tool ไม่เป็น" — dataset ต้องลดการให้รางวัลกับ think ยาวก่อน action, ห้ามสอน empty think, และรักษา inspect→act→verify loop ที่ดีไว้

---

## 3. ตรวจสอบข้อมูลภายนอก: อะไรจริง อะไรต้องแก้คำอ้าง

รายละเอียด/URL/หลักฐานเต็มอยู่ใน [evidence note](../research/2026-12-28-qwen4-efficient-behavior-evidence.md); สรุปเฉพาะที่กระทบการตัดสินใจ:

| ข้อกล่าวอ้างใน brief | ผลตรวจ | สิ่งที่ใช้จริง |
|---|---|---|
| สถาปัตยกรรม 40 ชั้น 3:1, 256 expert (8+1), 20B n-gram ชั้น 2, 1,048,576 context, Apache 2.0, 56.8B | **ยืนยัน** จาก model card/config/header count (56,823,261,843 params, 113.65 GB) | ใช้ model card + `config.json` |
| arXiv:2608.30320 เป็น paper ของ Qwen4-35B | **ผิดที่มาของ citation** — เป็น paper ของ Qwen3.8-Flash-Next (125B/6B + 51B n-gram) | ใช้ paper นี้เฉพาะ lineage ของสถาปัตยกรรม; อ้าง Qwen4-35B จาก card/config |
| `~2B MTP` / active 3B vs 3.8B | **ต้องอธิบาย:** `mtp.*` standalone ≈0.86B (1 layer); 2B นับ embedding+output head ที่ยืมมา; 3B = language layers ~2.81B, 3.83B = รวม vocab matrices | ระบุทั้งสองแบบและเกณฑ์การนับ; ไม่กระทบ dataset |
| vLLM #72149: `0.04% → 33.1–59.4%` (high), `50.5–89.9%` (low); "doom spiral", "hmm - hmm", "I'll stop thinking now and do it", `tool_choice="required"` | **กลไกหลักและตัวเลขหลักจริง แต่กรอบผิด:** 0.04% เป็น baseline single-turn high-effort ไม่ใช่ with-reasoning comparator; with-reasoning tool-step คือ high 16.9–29.6%, low 36.0–76.8% แล้ว empty block ทำให้เป็น 33.1–59.4% / 50.5–89.9% ใน 6 ของ 8 การเปรียบเทียบ (1 คู่กลับทาง); "doom spiral"/"hmm"/"I'll stop thinking…" ไม่อยู่ใน #72149 (เป็น community report/คำพรรณนา); `tool_choice="required"` อยู่ใน comment ของ llama.cpp (9/10 Q8_0, 10/10 IQ3_XXS คิดจนชน 32,768 แล้วไม่ call) | **ใช้กฎ: ห้าม empty `<think></think>` ใน thinking-mode context**; `preserve_thinking` default true; ต้อง audit ที่ rendered tokens ไม่ใช่แค่ JSON field |
| `preserve_thinking=false` เป็นสาเหตุหลักของการข้ามคิด | **เป็นตัวกระตุ้นส่วนหนึ่ง ไม่ใช่ทั้งหมด:** template default true; false จะลบ thinking ก่อน last user turn; ใน tool loop ปัจจุบันยังเก็บ reasoning อยู่; agent ที่ high + true ยังเสถียรกว่า | train/audit ด้วย `preserve_thinking=true`; ห้าม off/empty ปนใน tool history |
| Thai leaks 30.3/41.2/58.6% + English insertion 39.1–79.1% | **ยืนยันจาก iApp/OpenThai 2.2** (ไม่ใช่ Centillex/Patronus); Patronus เป็น Japanese (Chinese 58.3→5.0%, English 68.7→9.2%); `output.weight` row norm 0.42–0.64 และ `(` trap 0.9835→0.3351 เป็น secondary-only (Centillex summary; primary ไม่ได้ดึง); llama.cpp #34036 เป็น 15 ภาษาและ `presence_penalty=1.5` ทำให้ leak แย่ลง | เก็บภาษาไทย/EN tech terms + `(` เป็น data requirement; อย่าใช้ presence_penalty 1.5 แก้ leak; ระวัง loop regression (OpenThai 2.2.1: 27/200 Chinese prompt loops vs 0 เดิม; non-Chinese compliance 20/23→6/23) |
| BF16 ULP merge cliff 75.9/86.1%, joint vision SFT −14%, router tie 32.29→0%, Unsloth KLD 0.1467 vs 0.0777, omp-lora 0.511→0.753 | **ส่วนใหญ่ยืนยัน แต่ต้องระบุเงื่อนไข:** merge cliff = NF4 QLoRA quant→dequant + BF16 ULP (สองผลรวมกัน); 86.1% = 310 dense linears; joint vision −14% เป็นข้อเท็จจริง แต่ สาเหตุ "short captions" ไม่อยู่ในโพสต์; split-tower merge กู้คืนและ loops 19→22 | ใช้เป็นข้อควรระวังตอน DPO/merge/MTP; ไม่ได้แก้ใน dataset รอบนี้ |
| dymoo concise LoRA: supervise thinking สั้นเกินไปทำให้ `</think>` ถูกตัด premature (HumanEval −6.7pp, BFCL −6.0, HaluEval −9.2) | **พบเพิ่มเติมและสำคัญมาก** | ห้ามบีบ thinking จนทิ้งเหตุผล; ใช้ on-policy rewrite + `premise_coverage` hard gate; ไม่ cap complex edit/recovery; วัด `</think>` clipping rate ใน eval |

**Paper-backed dataset implications (เลือกที่ใช้จริง):** LiteCoT 100K เฉลี่ย 720 tokens ชนะ long CoT 800K (2505.19716); `The Danger of Overthinking` (2502.08235) พบ overthinking สูงสัมพันธ์กับ performance ต่ำ, เลือก candidate ที่ overthink น้อยกว่าได้ ~+30% และลด compute 43%; `Art of Efficient Reasoning` (2602.20945) ชี้ length bias ขึ้นกับ difficulty/correctness; `hybrid thinking` (2510.12680) เตือน mode leakage/off examples ปน; `Mind the Gap/SDFT/STaR/OPSD` หนุน on-policy rewrite; SAD 2505.13820 หนุน segment weighting (ทำแล้วใน `train/torch_ops.py` ของรอบก่อน, ยังไม่ probe บนการ์ด)

---

## 4. การปรับ dataset และ pipeline ที่ทำจริง

### 4.1 Prompt เขียน thinking ใหม่ (ใช้กับ Stage 1/2/3 รอบถัดไป)

- `scripts/v5_distill/prompts.py`
  - `STAGE1_SYSTEM_PROMPT`: เพิ่ม **DECIDE AND ACT** — "this trace covers exactly one step… state observation/hypothesis, decisive constraint/trade-off, why this action follows, then STOP"; ห้าม plan later steps/ทวน task/history/จำลอง code/geometry; ใช้ minimum tokens; `key_points` ≤6 atomic items
  - `ACTION_KIND_HINTS` + `build_stage1_messages(action_kind=…)`: inspect = 1–2 ประโยค target 60–250 chars / ceiling 700; command = ≤2 ประโยค target ≤450 / ceiling 1,000; edit_write/error_recovery = depth ตาม decision-relevant เท่านั้น; reply = verified facts only
  - `STAGE2_SYSTEM_PROMPT` + `EFFICIENCY_HINTS` + `build_stage2_messages(action_kind=…)`: เขียนสั้นที่สุดที่ยังรักษา key_points 100%; ห้าม restate history/checklist/alternatives; หยุดเมื่อ next action ชัด
  - `JUDGE_SYSTEM_PROMPT`: เพิ่ม **EFFICIENCY IS PART OF QUALITY** — shorter trace ที่ coverage เท่ากันได้คะแนนมากกว่า; penalize การทวน history/checklist และ over-explain routine action; `style_and_depth=2` ต้อง "as short as the action allows"; ไม่ penalize เพียงเพราะสั้นกว่า reference ถ้า premise_coverage ครบ
  - `STAGE1_STAR_BACKFILL_SYSTEM_PROMPT` (v5.1): เพิ่ม decide-and-act/stop-at-action เช่นกัน
- `scripts/v5_distill/pipeline.py`: ส่ง `action_kind` เข้า `build_stage1_messages`, `build_stage2_messages` (ทุก call site: run, export-stage2-batch, verify retry), `run_tier1_gates` (run + verify); call site ที่เคย falta acción (on-demand Stage 1) แก้แล้ว

### 4.2 Deterministic gate (`scripts/v5_distill/gates.py`)

- `ROUTINE_ACTION_MAX_CHARS = {"inspect": 700, "command": 1000}`; `run_tier1_gates(..., action_kind=...)` เพิ่ม reason `overlong_for_routine_action` และ metric `routine_cap_chars`
- **ไม่ cap** `edit_write` / `error_recovery` (รักษา progressive depth ตาม north star); `reply` ไม่ cap
- คง gate เดิม: verbatim_copy, progress lines, narrator run, unique 4-gram, self-check, paragraph Jaccard, exact sentence loop, list loop, fenced code, meta/scaffold leak, template tag, cut-at-token-cap, Thai missing-floor
- tests: `tests/test_guided_thinking_rewrite.py::test_tier1_caps_overlong_reasoning_for_routine_actions_only`, `test_stage_prompts_require_decision_first_concision_and_action_kind_budget` (ผ่าน)

### 4.3 นโยบาย dataset (`configs/filter_rules_v5.yaml` + `scripts/03_filter_rebalance.py`)

แยกไฟล์ policy ใหม่ ไม่แก้ default `filter_rules.yaml` เพื่อให้ build v4 เดิม reproducible และ tests เดิมไม่เปลี่ยนความหมาย; build v5 ใช้ `--config configs/filter_rules_v5.yaml`

| กฎใน `efficiency` | ค่า/พฤติกรรม | เหตุผลจากหลักฐาน |
|---|---|---|
| `rewritten_only_models: [claude-opus-5-6, claude-fable-5-2]` | assistant turn ของสองรุ่นนี้จะ `train=True` เฉพาะเมื่อมี `v5_source` (rewrite ที่ Stage 2+Stage 3 ผ่าน); summary เดิม (`I'm …ing`) เป็น context only; window ที่ไม่เหลือ rewritten taught turn ถูกทิ้ง (ไม่ตกไปสอนเป็น `off`) | baseline v5 ยังสอน original 44.5% (1,479 turn); narrator `I'm …ing` 21.4% ของ taught think turn — ต้นเหตุ loop ของ v4 (#109) |
| `readonly_think_chars: 1200` | turn ที่ทุก call เป็น read-only และ `len(think) > 1200` ถูก mark `failed="bloated_readonly"` (context only) ใช้กับทุกครูรวม protected | Qwen4 spent 182,358 think chars ใน 103 read-only steps; worst 13.4k ก่อน grep, 7.7k ก่อน read_image; baseline v5 ยังมี read-only taught turn ที่ >1200 อยู่ 51 turn (rewritten 31 + original 20); ตัดออก 14% ของ read-only taught turn (ถ้าใช้ 1500 = 26 turn, 1000 = 87 turn; ไม่ทำ) |
| `empty_thinking_context: fill` | thinking-mode example (`effort != "off"`) ที่มี assistant turn ว่าง: ถ้าเป็น `train=True` จะทิ้ง example; ถ้าเป็น `train=False` จะเติม `Next I will call the <tool> tool.` (หรือ `Next I will reply with the verified result.`) และคง `train=False`; `drop` ยังมีในโค้ด (config `empty_thinking_context: drop`) | 79% ของ thinking-mode examples ใน baseline v5 มี `<think></think>` ว่าง; ถ้า `drop` ทั้งหมดจะเหลือเพียง ~109 thinking examples (จาก 554 ที่สอน rewrite ได้) — สูญเสีย rewrites เกือบทั้งหมด; filling ทำให้ 0 empty โดยไม่สอนข้อความ synthetic (masked) |
| `effort_gears.low_below: 0` | thinking สั้นไม่ถูก label `low` อีก; ใช้ `high` (หรือ `xhigh` เมื่อ >4000 chars และเป็น Opus 5.6/Fable 5.2) | Deepseek Harness รัน Qwen4 ด้วย `reasoningEffort: high`; ต้องสอนว่าที่ high ก็คิดสั้นได้ — ไม่ใช่สั้น=low เท่านั้น |
| (คงเดิม) `bloated_plan_think_chars: 20000`, `max_off_share: 0.20`, `min_taught_chars_per_token: 0.3` | ไม่แก้ | หลัง rewritten-only มี 547 tool thinking examples และ density ต่ำกว่า 0.3 = 0 (ต่ำกว่า 0.4 = 53) จึงไม่ทำให้ข้อมูลหดเพิ่ม |

### 4.4 Invariant ตรวจ dataset (`train/check_dataset.py`)

- เพิ่ม `--forbid-empty-thinking` + `empty_thinking_turns(example)`: example ที่ `reasoning_effort != "off"` ต้องไม่มี assistant turn ใดมี `reasoning_content` ว่าง (รวม `train=False`) — ตรงกับ rendered `<think></think>` ของ template
- `off` example ไม่ถูกตรวจ (ตั้งใจไม่คิด)
- tests: `tests/test_check_dataset.py` (3 tests) ผ่าน

### 4.5 Test / smoke

- smoke build 6 v5-modified sessions ด้วย config ใหม่: 6/6 examples `high`, taught thinking rewritten 6, original 0, empty 0 (ก่อน build เต็ม)
- `python -m pytest tests/` → **553 passed, 1 skipped, 1 failed** — failure เดียวคือ `test_setup_vm.py::test_the_script_is_valid_bash` เพราะเครื่องนี้มี `C:\WINDOWS\system32\bash.EXE` แต่ WSL ไม่มี `/bin/bash` (`WSL ... execvpe(/bin/bash) failed`), เป็นปัญหา environment ไม่เกี่ยว diff นี้
- subset `tests/test_filter_rebalance.py tests/test_guided_thinking_rewrite.py tests/test_check_dataset.py`: **339 passed** หลังเพิ่ม tests ใหม่

---

## 5. ผลลัพธ์ dataset: v4 → v5 baseline → v5 adjusted


**หมายเหตุวิธีสร้าง (2026-12-28):** การ rebuild เต็มด้วย `03_filter_rebalance.py --config configs/filter_rules_v5.yaml` ถูก process pool ของ host ตัด 2 ครั้ง (BrokenProcessPool โดยไม่มี Python traceback; มี `LiveKernelEvent`/`nvlddmkm` event ใกล้เวลา crash) และรอบ 4-worker ยังไม่จบภายในเวลาที่ตั้งไว้ จึงหยุดรอบนั้นแล้วสร้าง `data/processed_r2g_v5` ด้วยการ **post-process แบบ deterministic จาก baseline build ที่เสร็จแล้ว** (`data/processed_r2g_v5_baseline`) โดยใช้ predicate เดียวกับ policy ใน config (`rewritten_only_models`, `readonly_think_chars`, `fill`, recompute effort) — `03` ใน working tree ถูกแก้ให้เติม filler ก่อนเช็ก token budget แล้วสำหรับ build รอบถัดไป; หลัง prune 6 examples ที่เกิน token cap, `check_dataset --forbid-empty-thinking` ผ่านตามผลด้านบน. smoke build 6 session และ build 200 session แรกด้วย 4 workers ผ่าน (110 s) แต่ full build ยังไม่เคยผ่านบน host นี้

| รายการ | v4 (`processed_r2g_v4`) | v5 baseline (`processed_r2g_v5_baseline`) | **v5 adjusted (`processed_r2g_v5`)** |
|---|---:|---:|---:|
| examples (train/val) | 1,915 (1,673/242) | 1,951 (1,707/244) | **1,759 (1,622/137)** |
| tokens — metadata / check_dataset | 16.41M / 16.41M | 17.64M / – (fail 1 example by 1 token) | **13.14M / 13.16M** |
| taught turns | 4,199 | 4,537 | **3,291** |
| taught thinking turns | 2,989 | 3,325 | **2,079** |
| — rewritten (`v5_source`) | 0 | 1,846 (55.5%) | **1,791 (86.1%)** |
| — original (not rewritten) | 2,989 | 1,479 (44.5%) | **288 (13.9%)** |
| examples with mixed original + rewritten taught thinking | 0 | 316 | **0** |
| examples with all taught thinking rewritten | 0 | 198 | **509** |
| empty `<think></think>` context turns in thinking-mode examples | 7,021 | 2,682 | **0** (2,185 non-taught context turns filled) |
| thinking-mode examples with any empty context block | 639 / 705 (90.6%) | 584 / 739 (79.0%) | **0 / 547 (0%)** |
| taught thinking chars p50 / p90 / p99 / max | 683 / 3,394 / 17,567 / 66,533 | 898 / 2,517 / 15,745 / 52,424 | **902 / 1,874 / 3,675 / 9,309** |
| taught thinking turns >3k / >10k chars | 332 / 89 | 267 / 72 | **48 / 0** |
| taught thinking turns starting `I'm …ing` | 1,479 (49.5%) | 711 (21.4%) | **49 (2.4%)** |
| taught thinking turns with progress/status line | 115 | 78 | **1** |
| taught inspect turns: count; p90 (max) | 296; 1,404 (19,619) | 361; 1,349 (19,619) | **224; 1,042 (1,196)** |
| taught command turns: p90 (max) | 1,668 (14,485) | 1,307 (14,485) | **1,178 (4,227)** |
| effort off / high / xhigh / low | 1,210 / 437 / 226 / 42 | 1,212 / 535 / 174 / 30 | **1,212 / 533 / 14 / 0** |
| taught tool calls Bash / Read / PowerShell / Write / Edit | 2,835 / 1,242 / 321 / 311 / 129 | 3,119 / 1,268 / 342 / 324 / 190 | **1,899 / 693 / 203 / 165 / 135** |
| dropped / pruned by the policy | – | – | **186 no-taught-thinking examples dropped; 51 overlong-readonly turns untaught; 6 examples pruned over 32,768** |

**สิ่งที่ตีความจากตาราง:** การปรับลด examples ลง 192 (1,951→1,759, −9.8%) และ taught turns 4,537→3,291 (−27.5%) แต่สิ่งที่สอนเปลี่ยนชัดเจน: rewritten share 55.5%→86.1%, original summaries 1,479→288 (เหลือเฉพาะ Opus 5.5/Sonnet ที่ไม่ใช่ summarised teacher), mixed voices 316→0, empty context 2,682 turn→0, thinking tail p99 15,745→3,675 และ max 52,424→9,309, >10k 72→0, inspect p90 1,349→1,042 (max 19,619→1,196), `I'm …ing` 21.4%→2.4%, progress/status line 78→1 · ข้อแลกเปลี่ยนคือ train 1,707→1,622 และ val 244→137 (เพราะ 186 examples ที่ไม่มี taught rewrite และการ prune 6 examples) — ต้องประเมินผลจริงหลังเทรน; ยังมี original summary 1,175 turn ที่เป็น context-only (ไม่สอน) และ filler 2,185 turn ที่เป็น synthetic context (ไม่นับ loss)

- `check_dataset`: `python -m train.check_dataset data/interim/qwen4_tokenizer_compat 32768 data/processed_r2g_v5/train.jsonl data/processed_r2g_v5/val.jsonl --images data/interim/images_v7 --forbid-empty-thinking` ผ่าน — `train.jsonl`: 1,622 examples, 12,787,868 tokens, median 397, trained tokens 3,294,301 (25.8%), 1,197 pictures / 725,443 picture tokens; `val.jsonl`: 137 examples, 375,093 tokens, median 302, trained tokens 86,238 (23.0%), 0 pictures. ก่อน prune มี 6 examples เกิน 32,768 (33,178; 32,787; 32,795; 32,776; 32,861; val 32,880) — เกิดจาก filler ที่ถูกเติมหลัง trim ใน build แรก และ picture token counter undercount เดิม (B2); prune แล้วบันทึกใน manifest (`pruned_over_token_limit`)
- manifest: `data/processed_r2g_v5/manifest.json` (`code_commit` = `674678a354a7833f43a94cf211c0dbba16ecd052` (working tree dirty; derived dataset), `code_dirty` = `true`, `rules_sha256` = `fafd87c2fec7af87d8e3c34d7cebce07d7bf570afb66970298eeb35fa9034014`)
- baseline (`data/processed_r2g_v5_baseline`) เก็บไว้เทียบเท่านั้น; **ห้ามเทรน** เพราะยังมี original 44.5% และ empty context 79% ของ thinking-mode examples

---

## 6. สิ่งที่ยังไม่ได้ทำ / ข้อจำกัด

1. **ยังไม่มี Stage 2 รอบใหม่:** ตัว prompt/gate/Judge ที่แก้มีผลกับ rewrite รอบถัดไป; ข้อมูลที่ build วันนี้ใช้ accepted เดิม 3,313 turn (rewrites เหล่านี้ถูกสร้างด้วย prompt เดิมก่อนแก้) ดังนั้น rewrites ที่ยาวเกิน 700/1,000 char ใน routine call ยังมีอยู่บางส่วน และ `readonly_think_chars: 1200` ตัดได้เฉพาะส่วนเกิน 1,200 — ถ้าต้องการให้ routine สั้นลงอีกต้องรัน Stage 2 รอบ 3 (ต้องใช้ GPU ที่ serve Qwen4 v4; ยังไม่ได้ตัดสินใจ/ไม่ได้เช่า)
2. **queue ที่ยังไม่ accepted 1,369 turn** (all_train 1,288 + v5.1 81) ยังเป็น context only; dataset v5 นี้จึงเป็น "rewrites ที่มีอยู่" ไม่ใช่ชุดสมบูรณ์ตามแผน v5 เดิม; เมื่อรันรอบ 3 ต้อง `apply` accepted ใหม่ → build ใหม่ (config เดิมใช้ซ้ำได้)
3. **v5.1 zero-think backfill:** accepted 573 turn ถูกใช้; turn ที่ไม่ผ่าน 81 ถูกเติมด้วย filler เฉพาะ context (ไม่สอน); ควรตรวจ `v5.1` เป็น dataset แยกหลังแก้ selection/val ตาม review เดิม (CUDA 86.85%, ไม่มี val holdout)
4. **`apply` duplicate match 1 รายการ:** `e63ca09beac951cf::m1::dbf2e397a430` ตรงกับ 2 Fable 5.2 sessions (บรรทัด 223 กับ 435 ของ normalized) — ได้ rewrite เดียวกันทั้งคู่; `rewrites_unapplied=0`, `rewrites_applied_twice=1`; ไม่ได้แก้ collision ของ `compute_session_id` รอบนี้
5. **filler เป็น context-only ไม่ใช่ reasoning จริง:** 2,185 turn ใน final build (train 1,989 + val 196) ถูกเติมจริงเป็น context-only; ข้อความสั้นและ grounded กับ tool call แต่เป็น synthetic context — ต้องตรวจตัวอย่างสุ่มหลัง build และ watch ว่าไม่ทำให้โมเดล imitate แบบกลไก; ทางเลือก `drop` เขียนไว้แล้วถ้าไม่ต้องการ
6. **ไม่มีการเทรน/ประเมินบน GPU ในรอบนี้:** ไม่มี eval ของ adapter, ไม่มี probe SAD/router/MTP; `configs/filter_rules_v5.yaml` ยังไม่ผ่าน probe จริง; การเทรนต้องใช้ validated review items ของ #110 ก่อน
7. **ความเสี่ยงจาก literature:** dymoo เตือนว่า concise SFT อาจทำให้ `</think>` ถูกตัดก่อน reasoning ครบ; เราจึงไม่ cap edit/recovery, เก็บ `premise_coverage` hard gate และไม่ตัด thinking ของ edit/progressive — แต่ยังต้องเพิ่ม metric `</think>` clipping rate / zero-reasoning rate / จำนวน loop หลังเทรน
8. **ข้อจำกัดของ audit:** 10 session (661 steps) เป็น sample เล็ก; Claude thinking summarized ไม่ใช่ raw; metric mental_sim/paralysis เป็น heuristic; ไม่ได้ยืนยัน primary Centillex report; ห้ามอ้าง arXiv:2608.30320 เป็น paper ของ Qwen4-35B (แก้ใน references/notes แล้ว)
9. **ไม่แก้:** tool schema/tool catalog ของ dataset (baseline/final มี string boolean ใน args = 0, malformed JSON = 0 ตาม metrics); Thai/CJK pipeline เดิมยังอยู่ (v5 language self-review); vision grounding ไม่ได้เพิ่มกฎใหม่; `preserve_thinking` ของ training template เป็น default true อยู่แล้ว — แต่ควรเพิ่ม audit ของ rendered token ids (`apply_chat_template(tokenize=True)`) ใน `check_dataset` ต่อไป

---

## 7. ขั้นตอนถัดไปที่แนะนำ (เรียงตามความคุ้มค่า)

1. อ่าน `data/processed_r2g_v5/manifest.json` + สุ่มตัวอย่าง thinking ใหม่ (โดยเฉพาะ routine call และ filler) 30–50 turn; ยืนยันด้วยตา
2. ตัดสินใจว่าจะรัน Stage 2 รอบ 3 เพื่อ rewrite 1,369 turn ที่เหลือด้วย prompt ใหม่หรือไม่ (ต้อง GPU/เวลา; prompt/gate พร้อมแล้ว) แล้ว rebuild `data/processed_r2g_v5`
3. ก่อนเช่า GPU: ปิด blockers ของ #110 (SAD memory/router patch/context-thinking/summary telemetry ตาม review) + เพิ่ม `--forbid-empty-thinking` ใน step `check_dataset` ของ runbook
4. ประเมิน base vs v4 vs v5 บน Deepseek Harness ด้วย metric ใหม่: zero-reasoning turn rate, max consecutive zero-reasoning, thinking chars before read-only call (p50/p90/max), output tokens/step tail, repeated identical call rate, `</think>` clipping rate, language leak rate, claim-evidence honesty; ใช้ sampling ตาม model card (`temperature=1.0, top_p=0.95, top_k=20, presence_penalty=0.0`) ไม่ใช้ greedy อย่างเดียว
5. ถ้าผลยังมี loop: ใช้ DPO pairs ที่มีอยู่แต่ระวัง BF16 ULP cliff (r=32/α=64, lr≈1.2–1.5e-5, merge FP32→Q8) และพิจารณา MTP realign หลัง checkpoint สุดท้าย

---

## 8. อ้างอิง

- Qwen4 audit: `data/analysis/qwen4_logs/qwen4_findings.md`, `qwen4_session_metrics.csv`, `qwen4_step_metrics.jsonl`, `qwen4_examples.json` (local/gitignored)
- Claude baseline: `data/analysis/claude_logs/claude_findings.md`, `claude_model_summary.json`, `claude_session_metrics.csv`, `claude_examples.json` (local/gitignored)
- [2026-12-28-qwen4-efficient-behavior-evidence.md](../research/2026-12-28-qwen4-efficient-behavior-evidence.md) — claim verdicts + primary URLs
- [2026-12-28-v5-trial-build-review.md](2026-12-28-v5-trial-build-review.md), [2026-12-28-v5.1-code-review-scrutinize.md](2026-12-28-v5.1-code-review-scrutinize.md), [2026-12-28-v5-pre-train-scrutinize-audit.md](2026-12-28-v5-pre-train-scrutinize-audit.md) — prior reviews this build must respect
- [2026-12-24-base-qwen4-dsh-diagnosis.md](2026-12-24-base-qwen4-dsh-diagnosis.md) — prior 3-session diagnosis
- [sharp-progressive-reasoning.md](../../Obsidian-MinosFT/project/sharp-progressive-reasoning.md), [qwen4-efficiency-dataset-policy.md](../../Obsidian-MinosFT/project/qwen4-efficiency-dataset-policy.md)
- vLLM #72149, HF discussions #169/#175, Qwen4 model card/config, and papers listed in the evidence note
