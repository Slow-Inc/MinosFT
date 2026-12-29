# Adaptive Thinking Tier Policy — v5.2 Behavioral SFT (2026-12-29)

- **สถานะ:** `CANONICAL AGREEMENT` (single source of truth สำหรับ Adaptive Thinking, Tier, source roles, Taste/SWE และ evaluation policy ของ v5.2)
- **ภาษา:** ไทย (research policy report; identifiers/fields เป็น English ตาม code/config; developer chat/report language)
- **เจ้าของการตัดสินใจ:** developer (ยืนยัน 2026-12-29 หลัง `/grill-me`)
- **Implementation refs:** policy PR [#124](https://github.com/Slow-Inc/MinosFT/pull/124) (`05ba703`); annotator/inventory PR [#125](https://github.com/Slow-Inc/MinosFT/pull/125) (`9b7d952`); docs sync 2026-12-29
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

- **Root-cause & autonomous discovery (B24/B25, added 2026-12-30):** เมื่อเจอบัคต้อง reproduce → trace ถึง root cause → แก้ที่ต้นเหตุ → verify hidden regression/affected call sites; หลีกเลี่ยง Write/Edit → follow-up patch chain และ context bloat; และต้องคิดต่อยอด/search **hidden bug / hidden task** ที่ prompt ไม่ได้ระบุได้จาก repo/tests/docs/หลักฐาน โดย assumptions ต้องมีหลักฐานและไม่ fabricated/ไม่ unrelated scope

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
  - `primary_quota_group`: `swe_behavior | taste_frontend_3d`; `tier_turns` (label ต่อ assistant turn); `effort_evidence`
- **Level calibration:** behavior gate เป็นหลัก + **envelope/guardrail จากข้อมูลจริง** (ไม่ใช่ median เป็นเป้าหมาย):
  - ใช้ distribution ของ converted thinking ทุก model/effort จัดกลุ่มตาม `task_tier` × `effort` เพื่อกำหนด envelope
  - T0/T1 ใช้ ceiling เดียวกันทุก effort (High/xHigh ไม่ทำให้ยาวขึ้น)
  - T2/T3 จึงเปิด ceiling ตาม effort ที่สูงขึ้น
  - รายงาน `effort=unknown` แยก ไม่ปนเป็นข้อสรุป
- **Effort reality (2026-12-29):** Fable 5.2 = High; Opus 5.6 = High (o01–o05) และ xHigh (o06–o35, Awwwards, Underspecified); Opus 5.5 = Medium เป็นส่วนมากใน repo + High บางครั้ง — **ไม่ fix model ต่อ Tier**; ทุก model ใช้ได้หลาย Tier ตาม task/effort/evidence

### 2.3 Initial deterministic annotator (2026-12-29)

- **Implementation:** `scripts/v5_distill/adaptive_tier.py`; `curate_pool` เรียก `annotate_example` แล้วเก็บ field ลง `metadata` ของตัวอย่าง + `manifest.items` + `coverage.by_*`; `tier_turns` เก็บ `message_index`/`train`/`task_tier`/`tier_phase`/`tier_transition` ต่อ assistant turn; field ระดับตัวอย่างสรุปจาก taught turn ที่มี tier สูงสุด (ถ้าไม่มี taught ใช้ทุก turn)
- **Tier rules:** T0 = no-tool direct/trivial; T1 = routine read-only/short command (รวม read-only ใน session ใหญ่); T2 = mutation/edit/verify command/error recovery; T3 = architecture/migration/refactor/multi-file cue ใน prompt **หรือ** 3+ structured Write/Edit files ใน turn เดียว (shell path tokens ไม่ทำให้เป็น T3); read-only ยัง T1; prompt-complexity heuristic คืนได้ T0/T2/T3 เท่านั้น — T1 เกิดขึ้นที่ action level (routine read-only)
- **Phase/transition rules:** `initial_plan` = turn แรกของงาน T3 (ถ้า turn แรกเป็น routine read, tier ยังเป็น T1 แต่ phase เป็น `initial_plan`) หรือ planning-only T2; `recover` = contiguous tool results ก่อนหน้าเป็น error; อื่น ๆ = `execute`; `tier_transition` เทียบ assistant turn ก่อนหน้า (`escalate`/`de-escalate`/`none`); final reply หลัง tools เป็น routine T1 (de-escalate)
- **Task family/quota:** pack labels `Frontend-Benchmark`/`Awwwards-Benchmark`/`Underspecified-Benchmark`/`STRATA Architectural` หรือ real-project prompt ที่มี web/UI/3D/taste evidence ชัดเจน → `taste_frontend_3d`; `Reasoning-Benchmark`/`Claude Creativity-Benchmark` → `other_weak_area`; `Fable 5.2 Benchmark`/real project/unknown named pack ที่ไม่ใช่ taste → `swe_deep_codebase`; prompt ที่เป็น repo/review/security context ชัดเจนถูกกันออกจาก taste; `primary_quota_group` = `taste_frontend_3d` สำหรับ taste และ `swe_behavior` สำหรับที่เหลือ — ตอนนี้ `other_weak_area` นับใน `swe_behavior` เพื่อให้ครบ 2 primary groups และรายงาน `task_family` แยกให้ตรวจ
- **Effort mapping:** Fable 5.2 = `high` (policy); Opus 5.6 Frontend `o01–o05` = `high`, `o06–o35` = `xhigh`; Awwwards/Underspecified = `xhigh`; `Reasoning-Benchmark` = `unknown`; Opus 5.5 = `unknown` ต่อ example (แม้ภาพรวมส่วนมาก Medium + High บางครั้ง; ต้องมี source config/`source_effort` จึงระบุ); real project ที่ไม่มีหลักฐาน = `unknown`; **ใช้เฉพาะ `metadata.source_effort` ที่ระบุชัด; ไม่ใช้ `reasoning_effort` หรือ `metadata.effort` ของ training tag เป็น source effort**; เก็บ `effort_evidence`
- **Benchmark inventory first pass (v8_2):** `BENCHMARK_PACK_PATTERNS`/`BENCHMARK_PROMPT_RE` อยู่ที่ `extractor.py` ที่เดียว (ใช้ร่วมกับ annotator) และจับ `Opus 5.6\Frontend-Benchmark`, `Underspecified-Benchmark`, `Reasoning-Benchmark`, `Awwwards-Benchmark` (ต้องมี `Opus 5.6\` path; ไม่จับข้อความ `Awwwards Benchmark` ลอย ๆ), Fable benchmark, Creativity, STRATA; probe = **first four user messages** (กรอง `role=user` ก่อน) จับ benchmark ได้ **144 records** = 53 Fable + 35 Frontend + 29 Underspecified + 14 Awwwards + 12 Reasoning + 1 Claude Creativity (Gemini; เดิม generic Awwwards pattern จับปน) — เทียบกับ 68 เดิม เพิ่ม **76 Claude Opus 5.6 records**; 2 path-mention records (project bootstrap และ Fable work session) ไม่ถูก flag เพราะไม่ใช่ task prompt
- **Upstream provenance (03):** `03_filter_rebalance.py` ตรวจ benchmark pack/effort จาก raw messages **ก่อน** `_clean` แทนที่ benchmark path เป็น `workspace`; เขียน `source_kind`/`benchmark_pack`/`source_effort`/`effort`/`effort_evidence` ลง example metadata; `curate_pool`/`annotate_example` ใช้ metadata เหล่านี้ก่อน fallback ไป prompt path/audit lines; มี end-to-end test ว่า metadata รอดหลัง path ถูก sanitize
- **Limitations:** heuristic นี้ยังต้อง manual audit sample ก่อน freeze final dataset; `task_family`/`primary_quota_group` mapping และ tier thresholds อาจปรับได้; held-out eval ยังเป็น suite ใหม่ภายนอก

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
- **Evaluation แยก 3 แกน:** SWE behavior B1–B25 + process metrics; Taste visual/design rubric + objective checks + prompt sensitivity; knowledge guardrail
- **B24/B25 evaluation (added 2026-12-30):** held-out bug-fix tasks with visible failing repro + hidden regression/affected call-site tests (symptom-only patch = fail); held-out hidden-bug/hidden-task tasks whose necessary defect/subtask is not disclosed in the prompt; score root-cause pass, follow-up edit rounds, post-write edit churn, context/token growth, hidden discovery/acceptance, missed-required-task, unrelated scope, evidence-backed explanation; definitions in v5.2 plan §2.1; never use collection benchmark logs as held-out eval.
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
- [x] deterministic Tier annotator (`task_tier` / `tier_phase` / `tier_transition` / `effort` / `task_family` / `primary_quota_group` / `tier_turns`) integrated in curation + unit/integration tests (2026-12-29)
- [ ] manual audit sample of annotated turns + tune rules before final dataset freeze
- [x] Taste/SWE quota metadata + manifests/coverage (`primary_quota_group`, `task_family`, `by_*` coverage)
- [x] first-pass benchmark inventory/effort mapping: expanded prompt detection (+76 Opus 5.6 records; 144 probe matches in v8_2), path/policy effort evidence, `unknown` reported separately
- [ ] full upstream benchmark/effort inventory audit (unknown-effort/edge cases) + manual spot-check
- [ ] held-out eval suite selection/inventory (new external suites; MangaDock; v4/v5.1 holdouts) และ leakage audit
- [ ] rebuild final dataset/validation after policy; existing previews are pre-policy
- [x] verification: affected suites (`test_adaptive_tier.py`, `test_v5_2_curation.py`, `test_guided_thinking_rewrite.py`, `test_filter_rebalance.py`) 417 passed; full suite under Git Bash 637 passed / 1 skipped (2026-12-29)
- [x] docs sync 2026-12-29: README/PRODUCT/DONE/plan/ledger/ADR/audit reports/Obsidian notes aligned to this canonical report
- [x] B24/B25 added to plan/report/taxonomy/README/ledger (2026-12-30): root-cause/low-churn editing + hidden bug/task discovery & autonomous extrapolation
- [ ] B24/B25 held-out hidden-test fixtures + baselines in Phase 5

## 8. Governance

ไฟล์นี้เป็น canonical สำหรับข้อตกลง Adaptive Thinking/Tier/Source/Taste/SWE/Eval; การเปลี่ยนข้อตกลงต้องแก้ไฟล์นี้ก่อน แล้วจึงแก้ plan/taxonomy/Home/ledger/code ตาม เพื่อไม่ให้ข้อมูลกระจายหลายจุด
