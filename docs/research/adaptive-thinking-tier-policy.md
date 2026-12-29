# Adaptive Thinking Tier Policy — v5.2 Behavioral SFT (2026-12-29)

- **สถานะ:** `CANONICAL AGREEMENT` (single source of truth สำหรับ Adaptive Thinking, Tier, source roles, Taste/SWE และ evaluation policy ของ v5.2)
- **เจ้าของการตัดสินใจ:** developer (ยืนยัน 2026-12-29 หลัง `/grill-me`)
- **เอกสารที่เกี่ยวข้อง:** [v5.2 plan](../superpowers/plans/2026-12-29-v5.2-behavioral-sft-plan.md) · [behavioral taxonomy](frontier-vs-qwen4-behavioral-taxonomy.md) · [Fable/Opus run policy](../../Obsidian-MinosFT/project/fable-52-priority-and-language.md)
- **หลักการ:** ถ้าเอกสารอื่นขัดกับไฟล์นี้ ให้ถือไฟล์นี้เป็น canonical และให้แก้เอกสารนั้นตาม ไม่เก็บข้อตกลงกระจายหลายที่

---

## 1. เป้าหมาย: Adaptive Thinking ไม่ใช่ Overthinking

Qwen4 ต้อง **คิดสั้นในงานง่ายแม้ใช้ High หรือ xHigh** และคิดละเอียดเฉพาะจุดที่งานต้องการ ตามแบบ Claude:

- **Effort = เพดาน/ตัวกระตุ้นการคิด** ไม่ใช่ตัวบังคับว่าต้องคิดยาว
- งานง่ายต้องเริ่มทำทันทีหรือคิดสั้นที่สุด; งานหลายขั้นตอน/ต้องวางแผนครั้งแรกจึงคิดละเอียด
- คิดแบบ **forward-only, direct, decision-complete**: ตรงไปตรงมา ชัดเฉพาะจุดที่ควร ไม่วน ไม่ restate ไม่ simulation ซ้ำ
- เริ่มทำแล้วเจองานยาก/หลักฐานใหม่ → **escalate** ความคิด; งานกลับเป็น routine → **de-escalate**
- ห้ามใช้ชื่อ model หรือระดับ effort เป็นตัวตัดสิน Tier

## 2. Task Tier (T0–T3) — ตัดสินจาก task + prompt + context

| Tier | ความต้องการของงาน | เป้าหมายการคิด |
|---|---|---|
| **T0 — Direct** | trivia/คำถามปกติ/ไม่ต้องใช้ tool หรือ planning | แทบไม่คิด → ตอบ/ลงมือทันที |
| **T1 — Routine** | single-step/bounded: read/grep/ls/simple edit/short command | คิดสั้นที่สุดเท่าที่พอตัดสิน action; หยุดเมื่อ action ชัด |
| **T2 — Complex-local** | multi-step local ที่ยังไม่แน่นอน: edit→verify, error recovery, small cross-file | คิดปานกลาง: เหตุผล, ข้อจำกัดสำคัญ, วิธีตรวจ |
| **T3 — Deep/Architecture** | ระบบ/หลายส่วน/ออกแบบ/เสี่ยง/ยาว/ย้อนกลับยาก | คิดละเอียดตามความจำเป็น: tradeoff, boundary, verification plan |

### 2.1 Dynamic per-turn

- Tier เป็น **state ต่อ assistant turn** ไม่ใช่ค่าคงที่ของ session
- `initial tier` มาจาก task + prompt; ระหว่างทำงาน reevaluate จาก tool result/หลักฐาน:
  - `initial_plan` เมื่อ規劃งานใหม่/หลายขั้นตอน
  - `execute` เมื่อลงมือตามแผน
  - `recover` เมื่อเจอ error/ผลลัพธ์ขัด expectations
  - `escalate` T1→T2/T3 เมื่อเจอความไม่แน่นอน/หลายไฟล์/ความเสี่ยง
  - `de-escalate` กลับ routine เมื่อสถานะชัด
- **Session complexity เป็น context/ceiling**; turn ที่ routine ภายใน session ใหญ่ยังเป็น T1 (ต้องคิดสั้น)
- ตัวอย่าง: `T1 + xHigh` ต้องยังคิดสั้น; `T3 + High` ได้ความละเอียดเท่าที่งานต้องการ

### 2.2 Evidence & labeling

ใช้ข้อมูลทั้งหมดที่เก็บได้ (real project + benchmark + Claude ทุก model/effort; converted thinking + task context) เป็นหลักฐาน:

- **Deterministic rule-based annotator** จาก task/prompt/context/action ที่มีอยู่ + **manual audit sample**; ไม่ใช้ model/effort เป็น feature
- เก็บ field แยก:
  - `task_tier`: `T0 | T1 | T2 | T3`
  - `tier_phase`: `initial_plan | execute | recover`
  - `tier_transition`: `escalate | de-escalate | none`
  - `effort`: ค่าที่รู้จาก source config/path; ไม่รู้ = `unknown`
  - `source_kind`: `real_project | benchmark`
  - `task_family`: `swe_deep_codebase | taste_frontend_3d | other_weak_area`
  - `source_model` / `source_effort` / `benchmark_pack` (เมื่อมี)
- **Level calibration:** behavior gate เป็นหลัก + **envelope/guardrail จากข้อมูลจริง** (ไม่ใช่ median เป็นเป้าหมาย):
  - ใช้ distribution ของ converted thinking ทุก model/effort จัดกลุ่มตาม `task_tier` × `effort` เพื่อกำหนด envelope
  - T0/T1 ใช้ ceiling เดียวกันทุก effort (High/xHigh ไม่ทำให้ยาวขึ้น)
  - T2/T3 จึงเปิด ceiling ตาม effort ที่สูงขึ้น
  - รายงาน `effort=unknown` แยก ไม่ปนเป็นข้อสรุป
- **Effort reality (2026-12-29):** Fable 5.2 = High; Opus 5.6 = High (o01–o05) และ xHigh (o06–o35, Awwwards, Underspecified); Opus 5.5 = Medium เป็นส่วนมากใน repo + High บางครั้ง — **ไม่ fix model ต่อ Tier**; ทุก model ใช้ได้หลาย Tier ตาม task/effort/evidence

## 3. Source roles และข้อมูลที่ใช้ train

- **Claude (Fable 5.2 / Opus 5.6 / Opus 5.5):** behavioral/thinking target; ทุก model ใช้ได้หลาย Tier
  - **Fable 5.2 + Opus 5.6** สอน **language/explanatory prose** เพิ่มเติม (coding explanations, tradeoffs, specialized communication) — tool-free prose; ไม่ใช้ tool-use เป็น language-only
  - **Gemini 4:** language/elegance prose เท่านั้น; **Gemini 4/Codex = comparison references only** ไม่ใช่ behavioral teachers/target
  - Legacy full/tool-use Gemini 56 records ใน `v8_2`/`v8_guided`: ไม่เลือก; ห้ามเข้า behavior (curation guard) และไม่ใช้ language-only extraction
- **Real project logs:** แกน **SWE / deep codebase / งานจริง** ของเรา
- **Benchmark logs:** ข้อมูลอุดจุดที่ Qwen4 ยังแย่ รวม **Frontend, 3D, Taste, UX/UI และ behavior อื่น ๆ** — **ใช้ train ได้ทั้งหมด** ไม่ใช่ held-out อีกต่อไป
  - Benchmark ไม่ถูกตัดด้วย `exclude_benchmark` สำหรับ training corpus; ใช้ทุกอย่างที่ใช้ได้ใน dataset รวม frontend (layout, design principles, UX/UI, frontend working methods และที่เกี่ยวข้อง)
  - Benchmark ที่เป็นงาน SWE-like (เช่น Fable CLI/parser/backend) จัด `task_family` ตามเนื้องาน ไม่เหมารวมว่าเป็น Taste
- **คำเตือน leakage:** เมื่อ benchmark ใช้ train แล้ว **ห้ามใช้ benchmark logs เดิมเป็น held-out eval**; evaluation ต้องเป็นชุดทดสอบใหม่ที่ไม่ได้อยู่ใน dataset

## 4. Taste Frontend/3D แยกจาก SWE — แต่สอน SWE behavior ด้วย

- **2 primary quota groups:**
  1. `swe_behavior` — real project logs + benchmark SWE tasks: deep codebase/work behavior
  2. `taste_frontend_3d` — Frontend/Awwwards/Underspecified/Fable visual/3D tasks: สี typography layout 3D composition/visual critique
- Taste task = **full loop**: design choice → plan → implement → verify/feedback → fix; จึงสอน **SWE behavior** ด้วย (planning, tool use, verification, recovery)
- **Primary quota:** Taste นับใน Taste; **ไม่ double-count** เป็น SWE quota
- **SWE behavior coverage/eval:** นับ Taste trajectories ด้วย (secondary `swe_behavior` tags + process metrics)
- Working mix ( freeze หลัง inventory): **SWE behavior ~75–85% tokens; Taste ~15–25% tokens**; Taste ต้องครอบคลุมหลาย genre/visual critique ไม่ถูก SWE กลบ และไม่กลบ deep codebase
- Primary SWE quota ไม่รวม Taste; รายงาน `primary_quota` และ `behavior_coverage` แยกกัน

## 5. Training และ Evaluation

- **Base `Qwen4-35B-A3B` + LoRA เดียว (one run)** — one-run เป็น developer constraint; **ยังไม่ยืนยันว่า one-run ดีกว่า/ไม่ด้อยกว่า multi-run** ต้องตัดสินจาก held-out eval; ถ้า task interference สูงอาจต้องพิจารณา separate adapter ในอนาคต
- **Held-out evaluation = ชุดใหม่ที่ต้องหา/กำหนดเพิ่ม** เช่น prompt set, codebase, benchmark suites ต่าง ๆ (SWE families ที่ Base รายงาน, WebDev/frontend, knowledge guardrail) — **ไม่อยู่ใน training corpus**; กำหนดรายละเอียด suites ได้เต็มที่โดยไม่ขัดกับข้อตกลงนี้
  - MangaDock held-out fullstack eval fixture (12 tasks) ใช้เป็น eval-only
  - v4/v5.1 holdout sessions เดิมยังเป็น eval guard
  - ต้องตรวจ overlap / leakage กับ training data (รวม benchmark logs) ก่อน freeze eval
- **Evaluation แยก 3 แกน:** SWE behavior B1–B23 + process metrics; Taste visual/design rubric + objective checks + prompt sensitivity; knowledge guardrail
- compare Base vs v5.2 (และ v4 ถ้ามี checkpoint) บน suite เดียวกัน; รายงาน accuracy/speed/directness/taste แยกกัน
- ไม่มี paid API/GPU/training/server ในขั้นวางแผน/แก้เอกสารนี้

## 6. สิ่งที่ถูก supersede

- **Fixed-model Tier mapping:** เดิม Tier1/Tier2/Tier3A/Tier3B ผูกกับ Fable/Opus/Gemini; ตอนนี้ **เลิก fix model ต่อ Tier** — ใช้ task-demand tier + effort/evidence; model เป็น source ตาม data ที่มี
- **`exclude_benchmark: true` สำหรับ training:** เดิมตัด benchmark ออกจาก dataset; ตอนนี้ **benchmark ใช้ train ได้** (ตั้ง `exclude_benchmark: false` สำหรับ training); ยังคง option `exclude_benchmark=true` ไว้สำหรับชุด eval/แยกวิเคราะห์ได้ แต่ไม่ใช่ default ของ training
- **SWE Full Stack ≥90% แบบรวม Taste:** เดิมนับ UI/3D/Taste อยู่ใน SWE Full Stack quota; ตอนนี้แยก **primary quota** `swe_behavior` กับ `taste_frontend_3d`; SWE behavior coverage ยังนับ Taste trajectories เป็น secondary
- **Old preview/evidence:** preview mega20/micro/curation ที่ build ด้วย `exclude_benchmark: true` เป็น **pre-policy evidence** ไม่ใช่ final dataset; final build ต้องใช้ policy นี้และ build ใหม่

## 7. Implementation checklist (เริ่มแก้แล้ว / ต้องทำต่อ)

- [x] canonical report นี้ + ลิงก์จาก plan/taxonomy/Home/ledger/Fable note/README/ADR 0001/UBIQUITOUS_LANGUAGE
- [x] `configs/filter_rules_v5_2.yaml`: `exclude_benchmark: false` สำหรับ training (comment ชี้ report นี้); pinned SHA-256 `f3746b77da7ef439079895ea591af1428a52ad5eb90caea470650645bce3a982`; test อัปเดตแล้ว
- [x] `extractor.extract_queue` / `_extract_opus55_long_horizon`: default `exclude_benchmark=False`; ยังรับ explicit `exclude_benchmark=True` สำหรับ eval/แยกชุด; CLI `06 extract --exclude-benchmark` เป็น opt-out สำหรับ eval/analysis
- [x] `curate_v5_2.curate_pool`: เคารพ `cfg.exclude_benchmark`; default include benchmark; benchmark provenance: selected benchmark examples get `metadata.source_kind="benchmark"`, `benchmark` tag, manifest item/session `benchmark` flag and `audit.benchmark_selected` (moved out of hard `gates`); legacy `exclude_benchmark_eval_only` triage is ignored for benchmark rows in include mode and still excludes non-benchmark rows
- [ ] Tier annotator (`task_tier` / `tier_phase` / `tier_transition` / effort / task_family) + manual audit
- [ ] Taste/SWE quota tags, manifests, up-stream benchmark inventory/effort mapping
- [ ] held-out eval suite selection/inventory (new external suites; MangaDock; v4/v5.1 holdouts) และ leakage audit
- [ ] rebuild final dataset/validation after policy; existing previews are pre-policy
- [x] verification: affected tests (`test_v5_2_curation.py`, `test_guided_thinking_rewrite.py`) 67 passed; full suite under Git Bash 611 passed / 1 skipped (2026-12-29)

## 8. Governance

ไฟล์นี้เป็น canonical สำหรับข้อตกลง Adaptive Thinking/Tier/Source/Taste/SWE/Eval; การเปลี่ยนข้อตกลงต้องแก้ไฟล์นี้ก่อน แล้วจึงแก้ plan/taxonomy/Home/ledger/code ตาม เพื่อไม่ให้ข้อมูลกระจายหลายจุด
