# Adaptive Thinking Tier Policy — v5.2 Behavioral SFT (2026-12-29)

- **สถานะ:** `CANONICAL AGREEMENT` (single source of truth สำหรับ Adaptive Thinking, Tier, source roles, Taste/SWE และ evaluation policy ของ v5.2)
- **ภาษา:** ไทย (research policy report; identifiers/fields เป็น English ตาม code/config; developer chat/report language)
- **เจ้าของการตัดสินใจ:** developer (ยืนยัน 2026-12-29 หลัง `/grill-me`)
- **Implementation refs:** policy PR [#124](https://github.com/Slow-Inc/MinosFT/pull/124) (`05ba703`); annotator/inventory PR [#125](https://github.com/Slow-Inc/MinosFT/pull/125) (`9b7d952`); docs sync 2026-12-29; Coder behavior gap audit + frozen raw-selection rubric v1.7 2026-12-30 ([audit report](2026-12-30-coder-behavior-target-audit.md))
- **เอกสารที่เกี่ยวข้อง:** [v5.2 plan](../superpowers/plans/2026-12-29-v5.2-behavioral-sft-plan.md) · [behavioral taxonomy](frontier-vs-qwen4-behavioral-taxonomy.md) · [Coder behavior audit & frozen rubric](2026-12-30-coder-behavior-target-audit.md) · [Fable/Opus run policy](../../Obsidian-MinosFT/project/fable-52-priority-and-language.md)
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

- **Coder behavior audit (B26–B43, added 2026-12-30; rubric v1.6):** read-only audit จากข้อมูลเดิมเพิ่ม targets สำหรับ Fullstack Engineer ที่ไว้ใจได้: **B26** cross-layer contract/access-rule; **B27** compatibility/schema/API; **B28** clarification/authority (+`B28.risk_stop`); **B29** spec-conflict; **B30** merge integration; **B31** decision note; **B32** communication; **B33** Thai/i18n; **B34** security/safe-boundary (conditional); **B35** change record/docs/PR; **B36** VCS/GitHub workflow; **B37** PR review/CI/merge loop; **B38** epistemic calibration/docs-research; **B39** compaction/long-context; **B40** safe bounded execution/host protection; **B41** production architecture/NFR under underspecified requirements; **B42** relation-aware targeted exploration/pre-edit understanding; **B43** cross-domain creative synthesis & research-backed design planning (v1.6; data: L1098 Fable Voxel Pangoda 1, Fable voxel benchmarks f13/f14/f15/f45, AETHER L1202; explicit prompt absent; unknown-queue/research partly desired extension; 8–12 thin-supply). Extensions ใต้ B เดิม (+13 v1.3, +4 v1.4, +4 v1.5, +5 v1.6) และ frozen raw-selection rubric v1.7 (v1.0–v1.6 never used) อยู่ใน [audit report](2026-12-30-coder-behavior-target-audit.md); B1–B43 active target range.
- **Knowledge-asymmetry & research-compensation policy (v1.7, developer clarification):** Frontier (Fable 5.2/Opus 5.6) has very large parametric knowledge and can sometimes solve without search; **Qwen4-35B-A3B (limited active params ~3B)** must compensate for ignorance with **real retrieved data from all sources** — web search, repo docs/source/tests, official/package docs, reference images, local files, tool experiments, memory/handoff. **Do not imitate frontier no-search on unknown-dependent facts**; frontier no-search voxel windows are design/planning/visual-verification examples, not research positives for Qwen. Research positives require actual research actions/verified citations; hidden eval includes knowledge-unknown tasks with search/tools; routine/known tasks stay direct (no over-search); no fabricated search/source/results; thin research-positive supply documented, never synthetic retrieval. B43 8–12 thin-supply; B38 research routing unchanged.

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
- **Evaluation แยก 3 แกน:** SWE behavior B1–B43 + process metrics; Taste visual/design rubric + objective checks + prompt sensitivity; knowledge guardrail
- **B24/B25 evaluation (added 2026-12-30):** held-out bug-fix tasks with visible failing repro + hidden regression/affected call-site tests (symptom-only patch = fail); held-out hidden-bug/hidden-task tasks whose necessary defect/subtask is not disclosed in the prompt; score root-cause pass, follow-up edit rounds, post-write edit churn, context/token growth, hidden discovery/acceptance, missed-required-task, unrelated scope, evidence-backed explanation; definitions in v5.2 plan §2.1; never use collection benchmark logs as held-out eval.
- **B26–B43 + extension evaluation (added 2026-12-30):** held-out fixtures per audit report §6 / plan Phase 5A — cross-layer auth/tenant hidden unauthorized tests (B26); compatibility old fixture/consumer/rollback (B27); paired ask-vs-act/authority gate (B28); conflict across prompt/docs/tests + all-sites update (B29); merge-conflict hidden tests + accurate landed/remaining report (B30); ADR citation facts/status consistency (B31); blind judge+regex communication rubric (B32); Thai `lang`/Intl/font/390+1440 clipping (B33); SQLi/traversal/XSS/IDOR + secret scan, conditional clean real windows (B34); docs/changelog/PR diff evidence (B35); VCS/GitHub workflow seeded dirty/staged/diverged repo + branch/worktree/commit/push/PR remote truth (B36); open PR with issue/review threads + failing/pending CI → fix/rerun/merge-ready truth (B37); docs-first/version-specific API/spec tasks with hidden docs/version traps + research-budget/stop/ask (B38); forced-compaction/long-context tasks with redo/context/evidence checks (B39); terminal-safety tasks with hang/interactive/foreground/resource/destructive-host traps + timeout/cleanup/orphan-port checks (B40); underspecified production/NFR briefs with multi-user/limited-hardware hidden concurrency/tenant/idempotency/restart-backup/resource/runbook checks (B41); multi-file relation-map/targeted-read tasks with hidden impact tests + token/noise/relevance checks (B42); creative briefs with design-decomposition/unknown-research/plan/multi-angle visual-console-FPS-interaction evaluation (B43); extension fixtures red→green, oracle/mutation, state-completeness, 3D/FPS, runtime assets/prod build, design tokens, retraction, fail-fast, delta-only follow-up, decisive default, scoped CLI output, YAGNI/reuse, retry/idempotency, reversible ops, CI triage, dependency reproducibility, clean deliverable. All new external suites, disjoint from training and collection benchmark logs; B34 is evidence-limited and conditional (≤10% new SWE additions; <5 clean anchors → documented shortfall/watchlist).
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
- [ ] manual audit sample of annotated turns + tune rules before final dataset freeze (include B26–B43/extension raw coverage)
- [x] Taste/SWE quota metadata + manifests/coverage (`primary_quota_group`, `task_family`, `by_*` coverage)
- [x] first-pass benchmark inventory/effort mapping: expanded prompt detection (+76 Opus 5.6 records; 144 probe matches in v8_2), path/policy effort evidence, `unknown` reported separately
- [ ] full upstream benchmark/effort inventory audit (unknown-effort/edge cases) + manual spot-check
- [ ] held-out eval suite selection/inventory (new external suites + B26–B43/extension fixtures; MangaDock; v4/v5.1 holdouts) และ leakage audit
- [ ] rebuild final dataset/validation after policy using frozen raw-selection rubric v1.6 (`rubric_version` in manifest); existing previews are pre-policy
- [x] verification: affected suites (`test_adaptive_tier.py`, `test_v5_2_curation.py`, `test_guided_thinking_rewrite.py`, `test_filter_rebalance.py`) 417 passed; full suite under Git Bash 637 passed / 1 skipped (2026-12-29)
- [x] docs sync 2026-12-29: README/PRODUCT/DONE/plan/ledger/ADR/audit reports/Obsidian notes aligned to this canonical report
- [x] B24/B25 added to plan/report/taxonomy/README/ledger (2026-12-30): root-cause/low-churn editing + hidden bug/task discovery & autonomous extrapolation
- [x] Coder behavior gap audit + frozen raw-selection rubric v1.7 (2026-12-30): B26–B43 + extension clauses (B36–B37 +7; B38 +5; B39–B40 +13; B41 +4; B42 +4; B43 +5) + rejected list + rubric `coder-behavior-rubric-v1.7-2026-12-30` in [audit report](2026-12-30-coder-behavior-target-audit.md); docs-only read-only audit from existing data (no new raw/API/GPU/model test); v1.0–v1.6 superseded before use (never used); knowledge-asymmetry policy added v1.7
- [ ] B24–B43 held-out hidden-test fixtures + baselines in Phase 5 (B26–B43/new extensions per audit report §3/§4/§6; B34 evidence-limited/conditional; B37/B38/B39/B41/B42/B43 thin-supply documented; B40 ≥12–15; B36 ≥12–15; B38 ≥12–15 + external_docs 8–12; B36/B37 main-vs-review split; thin-supply conditional targets documented); **knowledge-asymmetry gate (v1.7):** frontier no-search windows never selected as research positives; research positives need actual research actions/verified citations; hidden eval includes knowledge-unknown tasks with search/tools; routine/known tasks not over-searched; thin research-positive supply documented; no synthetic retrieval.
- [ ] apply frozen rubric v1.6 once to raw selection/rebuild; manifest records `rubric_version` (no mid-pass revision)

## 8. Coder behavior target audit & frozen raw-selection rubric v1.6 (2026-12-30)

- **Audit:** [2026-12-30 Coder behavior target audit](2026-12-30-coder-behavior-target-audit.md) — read-only from existing raw/audits; no new raw/API/GPU/model test; initial audit B26–B35 + v1.1 B36–B37 + v1.2 B38 + v1.3 B39–B40 + v1.4 B41 + v1.5 B42 + v1.6 B43 cross-domain creative synthesis + **v1.7 knowledge-asymmetry/research-compensation policy** (developer requests before selection; v1.0–v1.5 never used); evidence caveats explicit.
- **New targets B26–B43:** B26 cross-layer contract & access-rule verification; B27 compatibility-preserving schema/API change; B28 calibrated clarification & authority gate; B29 instruction/spec conflict reconciliation; B30 merge/conflict integration & post-merge verification; B31 evidence-backed design decision note; B32 direct, proportional, filler-free communication; B33 Thai/i18n typography & locale correctness; B34 security & safe-boundary handling (conditional/evidence-limited; ≤10% new SWE additions; <5 clean anchors → documented shortfall/watchlist); B35 change record/docs sync/PR hygiene; **B36 version-control & GitHub workflow integrity** (branch/worktree/status/commit/push/PR/remote-state truth; no destructive git without snapshot/approval; no secrets/PII); **B37 PR review, CI checks & merge-readiness loop** (read comments/checks → fix/rerun → verify approvals/gates → merge/report truth; thin-supply 8–12 documented; B36 ≥12–15). **B38 epistemic calibration & docs/source research before acting** (recognize unknown/version-specific gap; read authoritative local docs/docs external official source; verify version; cite file:line/URL+version; stop/ask when insufficient; 118/246 real edited sessions docs before first edit; Qwen 0/9; external research thin 37/756, 8–12 documented). **B39 compaction resilience & long-context discipline** (durable checkpoint, post-compaction rehydration/no-redo, selective long-context reads; thin-supply 8–12). **B40 safe bounded execution & host protection** (timeout/non-interactive/background→output/stop/cleanup, resource/host safety; ≥12–15). Extensions cover `B28.risk_stop` high-risk stop/ask, `B21.compact`, `B11.longctx`, `B14.guard`, `B40.resource`, `B4.targeted`, `B6.depth`, `B20.boundary`, `B23.micro`, `B23.user`, `B10.maint`, `B15.edge`, `B19.perf`. **B41 production architecture & NFR reasoning under underspecified requirements** (infer NFR/auth/tenant/data/concurrency/backup/observability/performance/maintainability from short production brief; hardware-aware simple architecture; tradeoffs/ADR; runnable auth/concurrency/idempotency/restart/backup/resource verification; real-project/runnable stack primary; benchmark underspecified design micro-arcs only; 8–12 thin-supply). **B42 relation-aware targeted exploration & pre-edit understanding** (relation map/entry/callers/imports/routes→services→DB/UI/configs/tests; targeted deep trace; evidence-based file/line selection; alternatives/tradeoffs; token/read/noise efficiency; no read-all/whole-repo dumps; real-project main primary; benchmark SWE/UI read-efficiency micro-arcs secondary; 8–12 thin). **B43 cross-domain creative synthesis & research-backed design planning** (decompose broad creative brief into design questions; explicit unknown queue → research cultural/aesthetic references instead of guessing; synthesize plan/tradeoffs; implement; verify multi-angle visual/console/FPS/interaction; benchmark creative/voxel/design + real design sessions; 8–12 thin). **v1.7 knowledge-asymmetry:** Frontier no-search/solved-from-memory voxel logs are not research positives for Qwen4-35B-A3B; research/unknown-queue positives require actual research actions/verified citations; hidden eval includes knowledge-unknown tasks with search/tools; routine/known tasks stay direct. Definitions, metrics and held-out eval are in plan §2.1/§6.1 and audit report §3.
- **Extensions (no new B ids):** tags `B4.failfast`, `B16.redgreen`, `B20.oracle`, `B15.state`, `B6.3d`, `B6.assets`, `B12.tokens`, `B7.retract`, `B24.delta`, `B10.default`, `B11.cli`, `B10.yagni`, `B15.retry`, `B8.reversible`, `B5.ci`, `B10.deps`, `B22.clean`, `B36.worktree`, `B36.commit`, `B36.push_pr`, `B36.issue`, `B37.checks`, `B37.review`, `B37.merge_ready`, `B38.local_docs`, `B38.external_docs`, `B38.version_check`, `B38.cite`, `B38.ask_or_stop`, `B28.risk_stop`, `B21.compact`, `B11.longctx`, `B14.guard`, `B40.resource`, `B4.targeted`, `B6.depth`, `B20.boundary`, `B23.micro`, `B23.user`, `B10.maint`, `B15.edge`, `B19.perf`, `B41.nfr`, `B41.constraints`, `B41.tradeoff`, `B41.verify_ops`, `B42.map`, `B42.trace`, `B42.select`, `B42.tradeoff`, `B43.decompose`, `B43.unknowns`, `B43.research`, `B43.plan`, `B43.verify`; count under parent B, conditional/task-matched only (audit report §4).
- **Frozen raw-selection rubric v1.7:** `coder-behavior-rubric-v1.7-2026-12-30` in audit report §6; **FROZEN for next raw selection/rebuild**; v1.7 supersedes v1.6 before use (v1.0–v1.5 never used); no mid-pass edits; reopen only developer decision/new evidence (→v1.8); manifest records `rubric_version`. Gates: Claude behavior target only; **knowledge-asymmetry rule (v1.7):** frontier no-search windows not research positives; research-positive windows need actual research actions/verified citations; hidden eval includes knowledge-unknown tasks with search/tools; routine/known tasks stay direct; no fabricated search/source/results; real-project main = SWE core; benchmark task-matched only; B41/B42 real-project/runnable/main primary; B43 benchmark creative/voxel/design + real design task-matched; creative benchmark never auth/DB/functional proof; B43 only creative/design/3D/voxel briefs with open-ended aesthetic/cultural/technical choices; B43 requires decomposition + explicit unknown queue when uncertain/absent + research/synthesis + plan/alternatives + implementation + multi-angle visual/functional verification; reject plan/mood-board-only, guessed cultural details, cliché/copy, unbounded browsing, verification-skipped; reject architecture monologue/read-all etc.; collection benchmark logs never held-out; quotas SWE 75–85% / Taste 15–25%; floors B1–B12 ≥15–20, B13–B43 ≥12–15 (B36 ≥12–15; B37–B39/B41–B43 8–12 thin; B38 ≥12–15 + external_docs 8–12; B40 ≥12–15; conditional B34/B35/B5.ci/B10.deps 6–12); manual audit includes B43 evidence.
- **Rejected/covered:** modularity by file count, generic readability/comments, always-ask/never-schema, universal TDD/tests/commit/pinning, more Read/Grep/explore/todo, orchestration, generic visual-QA/tokens/critique, generic security hardening, security-review as main behavior, bare read-only VCS commands as standalone positives, unsafe destructive git, PR-review-only workers as main behavior, always-browse/read-docs as universal ritual, research-only/unverified source dumps, fabricated citations, full-context dumps/handoff without resumed action, foreground/hanging jobs without cleanup, destructive host/system ops without approval/snapshot, generic polish advice without checks, architecture monologue/speculative distributed complexity/under-engineered auth/data integrity, production keyword without runnable verification, read-all/whole-repo/log dumps, exhaustive exploration as default, architecture monologue/unrequested refactor, skipping multi-file relation exploration, creative plan/mood-board without implementation/verification, guessing cultural details without unknown queue, cliché/copy/unbounded browsing, observability/cost (watchlist only) — see audit report §5; do not re-audit without new developer requirement/evidence.
- **Status:** docs-only; B26–B43 baselines/hidden fixtures/evaluator/raw selection/build/Stage 2/training remain pending/TBD; no new data harvested; v1.7 knowledge-asymmetry policy added.

## 9. Governance

ไฟล์นี้เป็น canonical สำหรับข้อตกลง Adaptive Thinking/Tier/Source/Taste/SWE/Eval; การเปลี่ยนข้อตกลงต้องแก้ไฟล์นี้ก่อน แล้วจึงแก้ plan/taxonomy/Home/ledger/code ตาม เพื่อไม่ให้ข้อมูลกระจายหลายจุด
