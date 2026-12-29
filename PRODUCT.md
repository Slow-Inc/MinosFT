# Product

<!-- lang:en -->
> This is the product brief (users, purpose, principles, evaluation). Output and
> config formatting conventions — since MinosFT is a Python ML/CLI pipeline with
> no frontend UI — live in **`DESIGN.md`**.

## Users
- **Primary user:** T4 Labs (`Slow-Inc`) agentic engineering developer running `Qwen4-35B-A3B` locally on dual-GPU hardware (28GB VRAM / 48GB DDR5).
- **Target harnesses:** Deepseek Harness, OpenCode Browser, `Strata-xeno`, and `xeno-skills`.

## Product Purpose
MinosFT is a LoRA SFT / Distillation pipeline that adapts `Qwen4-35B-A3B` to act **Tool-first** — calling real tools and verifying real environment output instead of looping or simulating execution inside `<think>`. It draws its name from Minos (judge and master of the labyrinth): judging from real tool evidence and leading the model out of reasoning loops. Sibling projects: [Kyron](https://github.com/Slow-Inc/Kyron), [OrionFX](https://github.com/Slow-Inc/OrionFX), [Lynos](https://github.com/Slow-Inc/Lynos), and `Hyperion`.

MinosFT **succeeds when** the LoRA-adapted model improves **Tool-first rate** and **Recovery rate**, lowers **Hallucinated runtime / loop rate**, maintains high **Tool schema validity**, passes **Reasoning regression checks** and leaks no CJK characters, across the target harnesses compared to the unmodified base model.

## Brand Personality
- **Evidence-driven:** Decisions come from real tool output and measured audit/eval numbers, not guesswork.
- **Disciplined:** Prefer parameter-efficient LoRA iteration and reproducible manifest-backed datasets over ad-hoc dumps.
- **Security-conscious:** Raw session logs never leave local disk unredacted and are strictly gitignored.

## Anti-references
- **Naive `<think>` stripping or flat length caps** — cutting reasoning blocks out or capping all `<think>` at a flat character limit degrades real planning and debugging capability instead of teaching `call -> observe -> fix -> verify`.
- **Simulating everything in `<think>` before acting** — writing multi-paragraph essays or working out the whole solution in one shot before a simple read-only/inspection tool call, instead of acting directly and taking feedback from real tools.
- **Hallucinated runtime** — accepting reasoning chains that simulate command output or guess file contents instead of calling a tool.
- **Full-weight fine-tune as baseline** — burns VRAM and risks degrading base reasoning before proving signal with LoRA.
- **Happy-path-only datasets** — dropping `is_error` tool results forfeits the recovery signal that teaches models to trust harness feedback.

## Core Principles
1. **Keep `<think>` intact — no flat cap** — shift behavior via SFT / Distillation on real `call -> observe -> fix -> verify` trajectories, never naive block deletion or flat character caps. Complex planning must **progress forward** (architecture planning, multi-file debugging, synthesis), never spin in circular self-check loops that bloat tokens.
2. **Never simulate or predict what a tool can answer** — do not compute, guess file contents, or predict tool outputs inside `<think>` when a tool can read or run it immediately. Stay **direct and low-overhead on simple tool calls even when `reasoning_effort` is HIGH**, and act on real tool feedback.
3. **Think briefly and act like Claude, write clearly like Gemini 4** — the first aim is Claude's way of working: a short thought, then the tool call (Fable 5.2, Opus 5.6). The second is clear, well-structured English and Thai as Gemini 4 and Fable 5.2 write it (developer, 2026-12-25). Thinking is taught from Claude only; Gemini 4 teaches language, through prose answers without tools and without its thinking (developer, 2026-12-26, #86).
4. **Keep Recovery trajectories** — an example where `is_error` is read, diagnosed and fixed is never dropped for holding a failure. It is no longer upweighted, and it passes the same selection as every tool-use example (341 of the 2,408 `recovery` examples of the pool are in `processed_r2g_v2`): the base model already recovers, and what it lacks is the short thought before acting (developer, 2026-12-25). Since #80 a tool-use example is chosen by how much it teaches for its size.
5. **Start with a LoRA adapter** — iterate fast and preserve general reasoning ability. Training runs on a rented GPU of 48 GB or more (RunPod since 2026-12-26; QLoRA on the served `UD-Q4_K_XL` GGUF); the local 28GB VRAM / 48GB DDR5 machine serves the model.

## Evaluation Metrics
Evaluated before and after LoRA training on the same real-world task suite across Deepseek Harness, OpenCode Browser, and `Strata-xeno`:

- **Tool-first rate:** fraction of tasks requiring file inspection or command execution where the model calls a tool instead of guessing.
- **Hallucinated runtime / loop rate:** frequency of simulated execution output or `<think>` loops without an intervening tool call.
- **Recovery rate:** fraction of `is_error` / error events where the model reads actual output and fixes the issue to pass.
- **Tool schema validity:** rate of tool calls and arguments matching the harness schema.
- **Reasoning regression check:** non-tool reasoning benchmark ensuring no unnecessary tool calls and no degradation of baseline answer quality.

`eval/judge.py` turns these into eight pass/fail criteria: lookup and recovery tasks, the same tool as the teacher, thinking length, reasoning, direct questions, schema validity, cut-off replies and CJK characters, and hard tasks. The `build` tasks are not judged by a criterion of their own; they count in schema validity, cut-off replies and CJK characters.

**Current policy (2026-12-29):** adaptive thinking depth follows the canonical [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md): task-demand T0–T3 per assistant turn, effort as a ceiling (easy tasks stay short even at High/xHigh), no fixed teacher per Tier, benchmark logs as training data for weak areas incl. Frontend/3D/Taste, separate `swe_behavior` and `taste_frontend_3d` primary quotas, and held-out eval on new external suites. The eight-criteria judge remains the legacy v4 evaluation harness; v5.2 adds Tier/evidence/process metrics and new external held-out suites. Behavioral targets include B24 root-cause resolution / low-churn editing (no Write/Edit patch chains) and B25 hidden bug/task discovery with evidence-backed autonomous extrapolation. The 2026-12-30 Coder behavior gap audit adds **B26–B43** (cross-layer contract/access-rule verification; compatibility-preserving schema/API change; calibrated clarification/authority gate; instruction/spec conflict reconciliation; merge/conflict integration; evidence-backed design decision note; direct/proportional/filler-free communication; Thai/i18n correctness; security/safe-boundary handling [conditional/evidence-limited]; change record/docs/PR hygiene; B36 version-control & GitHub workflow integrity; B37 PR review/CI/merge-readiness loop; B38 epistemic calibration & docs/source research before acting; B39 compaction resilience & long-context discipline; B40 safe bounded execution & host protection; B41 production architecture & NFR reasoning under underspecified requirements; B42 relation-aware targeted exploration & pre-edit understanding; v1.1 VCS/GitHub addendum, then v1.2 docs/research addendum, then v1.3 compaction/safety/craft addendum, then v1.4 production-architecture/NFR addendum, v1.5 relation-aware exploration addendum, v1.6 creative-synthesis addendum before use) and freezes the **raw-selection rubric v1.12** (including `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback` and expanded `B22.clean`) in the [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

## Data Safety & Inclusion
- Raw `data/` and `*.jsonl` session logs must never be committed to Git (credentials, private code, local paths).
- Run redaction and inspect at least one diff/sample pass before sharing any dataset slice externally.
<!-- lang:end -->

<!-- lang:th -->
> เอกสารนี้คือ product brief (ผู้ใช้, เป้าหมาย, หลักการ, แนวทางวัดผล) ส่วนมาตรฐานการจัดรูปแบบ output/config
> — เนื่องจาก MinosFT เป็น Python ML/CLI pipeline ที่ไม่มี frontend UI — อยู่ใน **`DESIGN.md`**

## ผู้ใช้
- **ผู้ใช้หลัก:** นักพัฒนาสาย agentic engineering ของ T4 Labs (`Slow-Inc`) ที่รัน `Qwen4-35B-A3B` บนเครื่อง local แบบ dual-GPU (VRAM รวม 28GB / DDR5 48GB)
- **Target harnesses:** Deepseek Harness, OpenCode Browser, `Strata-xeno` และ `xeno-skills`

## เป้าหมายของผลิตภัณฑ์
MinosFT คือ LoRA SFT / Distillation pipeline สำหรับปรับพฤติกรรม `Qwen4-35B-A3B` ให้ทำงานแบบ **Tool-first** — เรียกเครื่องมือและตรวจผลจากสภาพแวดล้อมจริงแทนการคิดวนหรือจำลองผลรันเองใน `<think>` ชื่อโปรเจกต์อ้างอิงจาก Minos (ผู้พิพากษาชี้ขาดและเจ้าแห่งเขาวงกต) เพื่อสะท้อนการตัดสินผลจากหลักฐานจริงที่ Tool คืนกลับมาและพาโมเดลออกจากเขาวงกตของการคิดวน โปรเจกต์ในซีรีส์เดียวกัน: [Kyron](https://github.com/Slow-Inc/Kyron), [OrionFX](https://github.com/Slow-Inc/OrionFX), [Lynos](https://github.com/Slow-Inc/Lynos) และ `Hyperion`

MinosFT **ประสบความสำเร็จเมื่อ** โมเดลที่ติด LoRA มี **Tool-first rate** และ **Recovery rate** สูงขึ้น ลด **Hallucinated runtime / loop rate** รักษา **Tool schema validity** ได้สูง ผ่าน **Reasoning regression check** และไม่มีตัวอักษร CJK หลุด เทียบกับ base model บน target harnesses

## บุคลิกและแนวคิด
- **ยึดหลักฐานจริง (Evidence-driven):** ตัดสินใจจากผล Tool และตัวเลข audit/eval ที่วัดได้จริง ไม่เดา
- **มีวินัย (Disciplined):** เลือกวนรอบทดลองเร็วด้วย LoRA และ dataset ที่มี manifest บันทึก rule ทุกรอบ
- **คำนึงถึงความปลอดภัย (Security-conscious):** ห้าม raw session logs ออกจากเครื่องโดยไม่ผ่านการ redact และกันออกจาก Git อย่างเคร่งครัด

## สิ่งที่ไม่ควรทำ (Anti-references)
- **การตัด `<think>` ทิ้งดื้อๆ หรือตั้ง flat length cap** — การหั่น reasoning block ออกหรือตัดทุก `<think>` ที่ความยาวคงที่จะทำลายความสามารถในการวางแผนและดีบักจริง แทนที่จะสอนจังหวะ `call -> observe -> fix -> verify`
- **การทดทุกอย่างในหัวก่อนลงมือทำทีเดียว** — การคิดเวิ่นเว้อหลายย่อหน้าหรือจำลองแผนทั้งหมดใน `<think>` ก่อนเรียกเครื่องมืออ่าน/ตรวจข้อมูลธรรมดา แทนที่จะลงมือเรียกเครื่องมือตรงไปตรงมาแล้วรับ feedback จริงมาทำต่อ
- **Hallucinated runtime** — การยอมรับลำดับความคิดที่จำลองผลคำสั่งหรือเดาเนื้อหาไฟล์เองแทนการเรียก Tool
- **เริ่มจาก full-weight fine-tune** — เปลือง VRAM และเสี่ยงทำให้ความสามารถ reasoning เดิมเสื่อมก่อนพิสูจน์ผลด้วย LoRA
- **ชุดข้อมูลที่มีแต่ happy path** — การทิ้งตัวอย่าง `is_error` ทำให้เสียสัญญาณการกู้คืนที่สอนให้โมเดลเชื่อ feedback ของ harness

## หลักการออกแบบ 5 ข้อ
1. **ไม่ตัด `<think>` ทิ้งดื้อๆ และไม่ตั้ง flat length cap** — เปลี่ยนพฤติกรรมผ่าน SFT / Distillation จาก trajectory จริงที่มีจังหวะ `call -> observe -> fix -> verify` การคิดวางแผนซับซ้อนต้อง **คืบหน้าไปข้างหน้าจริง** ไม่ใช่การวนตรวจสอบตัวเองซ้ำๆ จน token บาน
2. **ไม่คิด/ทดในหัวหรือคาดการณ์ผลของเครื่องมือเอง** — ถ้าเครื่องมืออ่านหรือรันให้คำตอบได้ทันที ต้องเรียกใช้ตรงๆ แล้วรับ feedback จริงแทนการเดา และต้อง **ตรงไปตรงมา ไม่คิดเยอะในงานง่ายๆ (เช่นเรียก Tool) แม้จะตั้ง `reasoning_effort` ไว้สูงก็ตาม**
3. **คิดสั้นแล้วลงมือแบบ Claude เขียนชัดแบบ Gemini 4** — เป้าหมายแรกคือวิธีทำงานของ Claude: คิดสั้น ๆ แล้วเรียก tool (Fable 5.2, Opus 5.6) เป้าหมายที่สองคือภาษาอังกฤษและไทยที่ชัดเจน มีโครงสร้าง แบบที่ Gemini 4 และ Fable 5.2 เขียน (developer, 2026-12-25) thinking สอนจาก Claude เท่านั้น ส่วน Gemini 4 สอนภาษา ผ่านคำตอบร้อยแก้วที่ไม่มี tool และไม่มี thinking ของมัน (developer, 2026-12-26, #86)
4. **เก็บ Recovery trajectories ไว้** — ตัวอย่างที่เจอ `is_error` แล้วอ่าน error จริง วินิจฉัย และแก้ จะไม่ถูกทิ้งเพราะมีความล้มเหลวอยู่ในนั้น แต่ไม่ถ่วงน้ำหนักเพิ่มแล้ว และต้องผ่านการคัดเลือกแบบเดียวกับตัวอย่างที่ใช้ tool ทุกตัว (ตัวอย่าง `recovery` 341 จาก 2,408 ใน pool อยู่ใน `processed_r2g_v2`): base model กู้คืนได้อยู่แล้ว สิ่งที่ขาดคือการคิดสั้น ๆ ก่อนลงมือ (developer, 2026-12-25) ตั้งแต่ #80 ตัวอย่างที่ใช้ tool ถูกเลือกจากปริมาณที่มันสอนเมื่อเทียบกับขนาด
5. **เริ่มจาก LoRA adapter** — วนรอบทดลองเร็ว และคุมไม่ให้ความสามารถใช้เหตุผลเดิมเสื่อม การเทรนรันบน GPU ที่เช่า ขนาด 48 GB ขึ้นไป (RunPod ตั้งแต่ 2026-12-26; QLoRA บน GGUF `UD-Q4_K_XL` ตัวที่ใช้รันจริง) ส่วนเครื่อง 28GB VRAM / 48GB DDR5 ใช้รันโมเดล

## ตัวชี้วัดการประเมินผล (Evaluation Metrics)
เทียบผลก่อนและหลังเทรน LoRA บนชุดโจทย์จริงชุดเดียวกันภายใต้ Deepseek Harness, OpenCode Browser และ `Strata-xeno`:

- **Tool-first rate:** สัดส่วนงานที่ต้องอ่านไฟล์หรือรันคำสั่งแล้วโมเดลเลือกเรียก Tool แทนการเดาคำตอบ
- **Hallucinated runtime / loop rate:** ความถี่ที่โมเดลจำลองผลรันเองหรือคิดวนใน `<think>` โดยไม่มี tool call คั่น
- **Recovery rate:** สัดส่วนครั้งที่เจอ error / `is_error` แล้วอ่านผลลัพธ์จริงกลับมาแก้จนผ่าน
- **Tool schema validity:** อัตราการส่ง tool call และ argument ถูกต้องตาม schema ของ harness
- **Reasoning regression check:** เทียบงานใช้เหตุผลทั่วไปที่ไม่ต้องเรียก Tool เพื่อให้แน่ใจว่าไม่เรียก Tool พร่ำเพรื่อและคุณภาพคำตอบเดิมไม่ตก

`eval/judge.py` แปลงตัวชี้วัดเหล่านี้เป็นแปดเกณฑ์ผ่าน/ไม่ผ่าน: งาน lookup และ recovery, เลือก tool ตรงกับครู, ความยาวของ thinking, reasoning, คำถามตรง, ความถูกต้องของ schema, คำตอบที่ถูกตัดและตัวอักษร CJK, และงานยาก (hard) ส่วนงาน `build` ไม่มีเกณฑ์ของตัวเอง แต่ถูกนับในความถูกต้องของ schema, คำตอบที่ถูกตัด และตัวอักษร CJK

**นโยบายปัจจุบัน (2026-12-29):** ความลึกในการคิดตาม [Adaptive Thinking Tier Policy](docs/research/adaptive-thinking-tier-policy.md) — T0–T3 ต่อ assistant turn ตาม task demand, effort เป็นเพดาน (งานง่ายคิดสั้นแม้ High/xHigh), ไม่ fix teacher model ต่อ Tier, benchmark logs เป็น training data สำหรับจุดอ่อนรวม Frontend/3D/Taste, primary quotas แยก `swe_behavior` กับ `taste_frontend_3d`, held-out eval ใช้ชุดใหม่ภายนอก; 8-criteria judge เดิมเป็น evaluation harness ของ v4 ส่วน v5.2 เพิ่ม Tier/evidence/process metrics และ held-out suites ใหม่; includes B24 root-cause/low-churn editing และ B25 hidden bug/task discovery + autonomous extrapolation; เพิ่ม **B26–B43** (cross-layer contract/access-rule; schema/API compatibility; calibrated clarification/authority gate; spec-conflict reconciliation; merge/conflict integration; evidence-backed design decision note; direct/proportional communication; Thai/i18n correctness; security/safe-boundary [conditional/evidence-limited]; change record/docs/PR hygiene; B36 version-control & GitHub workflow integrity; B37 PR review/CI/merge-readiness loop; B38 epistemic calibration & docs/source research before acting; B39 compaction resilience & long-context discipline; B40 safe bounded execution & host protection; B41 production architecture & NFR reasoning under underspecified requirements; B42 relation-aware targeted exploration & pre-edit understanding; v1.1 VCS/GitHub addendum, then v1.2 docs/research addendum, then v1.3 compaction/safety/craft addendum, then v1.4 production-architecture/NFR addendum, v1.5 relation-aware exploration addendum, v1.6 creative-synthesis addendum before use) และ freeze **raw-selection rubric v1.12** (รวม `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback` และขยาย `B22.clean`) ใน [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md)

## ความปลอดภัยของข้อมูลและข้อควรระวัง
- ห้าม commit โฟลเดอร์ `data/` หรือไฟล์ `.jsonl` ดิบขึ้น Git (อาจมี credentials, โค้ด private และ local paths)
- ก่อนแชร์ dataset หรือ sample ตัวอย่างออกนอกเครื่อง ให้ผ่านขั้น redact และสุ่มตรวจ diff/output อย่างน้อยหนึ่งรอบเสมอ
<!-- lang:end -->

<!-- legacy English-only addenda v1.6–v1.10: retained verbatim; their rubric versions are superseded before use. -->

**B43 addendum (2026-12-30, rubric v1.6):** Cross-domain creative synthesis & research-backed design planning — broad creative briefs are decomposed into design questions; unknown cultural/aesthetic/technical details enter an explicit research queue (never guessed) and are researched before dependent design decisions; research is synthesized into a design plan/tradeoffs, then implemented and verified visually/functionally (multi-angle screenshots, console/shader errors, FPS/load, interaction). Creative benchmark tasks are training data only and never prove auth/DB/functional production claims. B43 is 8–12 thin-supply documented. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Knowledge-asymmetry addendum (2026-12-30, rubric v1.7):** Frontier can sometimes answer from its large parametric knowledge without search; Qwen4-35B-A3B (limited active params ~3B) must compensate by retrieving real data from all sources and recording unknown gaps instead of guessing. B43/B38 research components are Qwen-compensation policy, not frontier no-search imitation; no-search frontier logs are not research positives. Hidden eval includes knowledge-unknown tasks with search/tools; routine/known tasks stay direct. v1.7 supersedes v1.6 (v1.0–v1.6 never used). See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Strategic direction addendum (2026-12-30, rubric v1.8):** Coding does not always need huge parameter counts; **raw capability + work discipline + high-efficiency workflow** are primary. Moderate core knowledge (algorithms/logic/software engineering concepts) suffices; out-of-weight knowledge is compensated by **search/retrieval from all sources**. v1.7's “limited active params ⇒ search” must not mean search replaces capability/workflow: do not over-search known/core coding tasks, under-search unknown facts, use search as a crutch for weak coding/planning/verification, or pursue encyclopedic knowledge. Eval adds held-out raw-capability (algorithm/logic/coding) + workflow efficiency + closed-book reasoning/knowledge guardrail (GPQA is Google-proof scientific reasoning, not retrieval) + search-enabled knowledge-unknown tasks. v1.8 supersedes v1.7 (v1.0–v1.7 never used); active B1–B43 unchanged. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Creative search-depth addendum (2026-12-30, rubric v1.9):** In creative/3D/voxel work, search is allowed and **should** be used: Qwen4-35B weight knowledge may give coarse landmark/general facts but not fine detail/form/setting; extrapolate from the prompt how much/what to search; identify subject/landmark; search fine detail + setting/context beyond weights; curate coherent complementary iconic elements (torii/lake/mountain/Japanese weather/temples/gassho-zukuri/ryokan/tea house/Japanese house/bonsai) matched to subject — not random clutter; adaptive search budget (not none/endless); cite/verify. B43 adds `B43.identify`/`scope`/`detail`/`curate`; no-search frontier voxel logs remain plan/visual-verify only, not research positives; B43 8–12 thin-supply; v1.9 supersedes v1.8 (v1.0–v1.8 never used). See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Visual-reference grounding addendum (2026-12-30, rubric v1.10):** Frontier creative/3D detail comes from fine detail in weights; Qwen4-35B often renders bare shapes (rough shape known, detail missing), while its strong pure reasoning can exploit real references. Creative/3D/voxel search must include **real visual references** (images/photos/assets — not text only), actually view/analyze them (image search/read_image/browser/contact sheets), extract detail (silhouette/proportion/ornament/surface texture/material/color/lighting/context), transfer into voxel/3D under budget, compare render-vs-reference and iterate; cite/license; no fabricated refs. B43 adds `B43.visual_refs`/`B43.surface_detail`; no-search frontier voxel logs are not visual-research positives; v1.10 supersedes v1.9 (v1.0–v1.9 never used); B43 8–12 thin-supply. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

<!-- lang:en -->
**Behavior-bottleneck benchmark evidence addendum (2026-12-30, rubric v1.11):** Verified public profile — DeepSWE `61.8`/NL2Repo `51.7`; SWE-rebench `29.7%` resolved (pass@3 `49.0%`, `29.9M` tokens/problem); FrontierCode `16.1%`; Terminal-Bench `21.2` vendor / `21.7` AA; LiveBench 2.0 Agentic `24.7`, Coding `53.1`, Reasoning `75.8`, Research `77.5`; AA `278k` output tokens and `49.6` min/task at xhigh — supports **behavior-first focus** because behavior/long-horizon execution is the main bottleneck in the available data. GPQA is a closed-book scientific-reasoning guardrail (Google-proof, not retrieval); LiveBench Coding `77.8` and supplied AIME/Furniture Assembly/Physical Engineering's Last Exam/FrontierMath/CritPt/Mystery/Chess figures are unverified/not used; raw-capability/architecture ceiling remains. No new target (B1–B43); v1.11 supersedes v1.10 (v1.0–v1.10 never used). See [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md) and [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
<!-- lang:end -->

<!-- lang:en -->
**Behavior guardrail extensions addendum (2026-12-30, rubric v1.12):** After a Claude-first check of 899 target sessions (Opus 5.5 514, Opus 5.6 329, Fable 5.2 56) plus existing audits, Claude has partial-to-strong evidence for all four developer-proposed habits, but coverage is uneven. Workspace hygiene is already covered by `B22.clean` (+ `B36`/`B14`/`B40`), so v1.12 expands `B22.clean` instead of duplicating `B36.hygiene`; stop-loss overlaps `B4.failfast`/`B17`/`B28.risk_stop`, test integrity/minimal diff overlaps `B16.redgreen`/`B20.oracle`/`B24.delta`/`B10.yagni`, and evidence pushback overlaps `B7.retract`/`B29`/`B32`. v1.12 adds extension tags `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback` under existing B targets; no new B number (B1–B43 unchanged); v1.12 supersedes v1.11 (v1.0–v1.11 never used). Caveats: the exact 2–3-hypothesis threshold and test-weakening/incidental-edit/false-premise rates are unmeasured; user-premise pushback evidence is thin (L1179); baseline/eval TBD Phase 5. See [Claude behavior-extension evidence](docs/research/2026-12-30-claude-behavior-extension-evidence.md) and [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
<!-- lang:end -->

<!-- lang:th -->
**Behavior-bottleneck benchmark evidence addendum (2026-12-30, rubric v1.11):** public profile ที่ตรวจแล้ว — DeepSWE `61.8`/NL2Repo `51.7`; SWE-rebench `29.7%` resolved (pass@3 `49.0%`, `29.9M` tokens/problem); FrontierCode `16.1%`; Terminal-Bench `21.2` vendor / `21.7` AA; LiveBench 2.0 Agentic `24.7`, Coding `53.1`, Reasoning `75.8`, Research `77.5`; AA `278k` output tokens และ `49.6` min/task ที่ xhigh — หนุน **behavior-first focus** เพราะ behavior/long-horizon execution เป็นคอขวดหลักในข้อมูลที่มีอยู่. GPQA เป็น closed-book scientific-reasoning guardrail (Google-proof ไม่ใช่ retrieval); LiveBench Coding `77.8` และตัวเลข AIME/Furniture Assembly/Physical Engineering's Last Exam/FrontierMath/CritPt/Mystery/Chess ที่ได้รับมาเป็น unverified/ไม่ได้ใช้; ยังมี raw-capability/architecture ceiling. ไม่มี target ใหม่ (B1–B43); v1.11 supersedes v1.10 (v1.0–v1.10 ไม่เคยถูกใช้). ดู [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md) และ [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
<!-- lang:end -->

<!-- lang:th -->
**Behavior guardrail extensions addendum (2026-12-30, rubric v1.12):** หลังเช็ก Claude ก่อนเพิ่มจาก 899 target sessions (Opus 5.5 514, Opus 5.6 329, Fable 5.2 56) + audit เดิม พบหลักฐาน partial-to-strong ทั้ง 4 นิสัยที่ developer เสนอ แต่ coverage ไม่เท่ากัน. Workspace hygiene อยู่ใน `B22.clean` (+ `B36`/`B14`/`B40`) แล้ว จึงขยาย `B22.clean` ไม่ตั้ง `B36.hygiene` ซ้ำ; stop-loss overlapping `B4.failfast`/`B17`/`B28.risk_stop`, test integrity/minimal diff overlapping `B16.redgreen`/`B20.oracle`/`B24.delta`/`B10.yagni`, evidence pushback overlapping `B7.retract`/`B29`/`B32`. v1.12 เพิ่ม extension tags `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback` ใต้ B เดิม; ไม่มีเลข B ใหม่ (B1–B43 คงเดิม); v1.12 supersedes v1.11 (v1.0–v1.11 ไม่เคยถูกใช้). Caveats: threshold 2–3 hypotheses และ test-weakening/incidental-edit/false-premise rates ยังไม่วัด; user-premise pushback หลักฐานบาง (L1179); baseline/eval TBD Phase 5. ดู [Claude behavior-extension evidence](docs/research/2026-12-30-claude-behavior-extension-evidence.md) และ [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
<!-- lang:end -->
