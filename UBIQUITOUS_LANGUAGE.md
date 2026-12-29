<!-- lang:en -->
# Ubiquitous Language

Canonical term glossary for MinosFT. When a term appears in **bold**, use it exactly
as written — in code identifiers, PR descriptions, issue titles, and team conversations.

## Core concepts

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **SWE Full Stack** | The official umbrella for all real developer work in MinosFT: fullstack/backend, database/data, UI/3D/game, kernel/systems, research code/experiments, ML engineering, repo merge/debug/test/refactor/CI/PR/release, and error recovery. UI/3D and kernel/research are **subdomains** of SWE Full Stack, not non-SWE. **2026-12-29 Adaptive Thinking Tier Policy:** primary quotas are separate — **`swe_behavior`** (~75–85% train tokens) and **`taste_frontend_3d`** (~15–25% train tokens); SWE Full Stack remains the domain umbrella for subdomain/density coverage, and Taste trajectories count toward SWE behavior coverage/eval. Only language/trivial/support prose is non-SWE. | SWE-family, SWE umbrella, UI-vs-SWE, kernel-vs-SWE |
| **Adaptive Thinking Tier Policy** | Developer-confirmed canonical policy (2026-12-29, [docs/research/adaptive-thinking-tier-policy.md](docs/research/adaptive-thinking-tier-policy.md)): Qwen4 thinks only as deeply as the task needs. Tier is task-demand **T0–T3 per assistant turn** with dynamic escalation/de-escalation; **effort is a ceiling/trigger**, not an obligation; no teacher model is fixed to a Tier; benchmark logs are training data for weak areas; held-out eval uses new external suites. | fixed tier mapping, effort budget, thinking cap |
| **Task Tier (T0–T3)** | Per-turn task-demand label: T0 direct/trivial, T1 routine/bounded, T2 complex-local/verify/error recovery, T3 deep/architecture/risky. Labeled from task + prompt + context/evidence; model and effort are stored separately and never decide the Tier. | teacher tier, model tier, session tier |
| **Adaptive Thinking** | Task-conditioned thinking depth: think only as deeply as the task needs; **effort is a ceiling/trigger**, not an obligation; easy tasks stay short even at High/xHigh; forward-only, decision-complete. Governed by **Adaptive Thinking Tier Policy**. | fixed thinking budget, effort-driven verbosity, chain-of-thought length target |
| **Tier annotator** | Deterministic rule-based annotator (`scripts/v5_distill/adaptive_tier.py`) that labels curated examples before training; manual audit remains pending before freeze. | model tier picker, LLM judge |
| **Tier metadata fields** | `task_tier` (`T0`–`T3`), `tier_phase` (`initial_plan`/`execute`/`recover`), `tier_transition` (`escalate`/`de-escalate`/`none`), `tier_turns` (per-assistant-turn labels), `effort`/`source_effort`/`effort_evidence` (`unknown` allowed), `source_kind` (`real_project`/`benchmark`), `benchmark_pack`, `task_family` (`swe_deep_codebase`/`taste_frontend_3d`/`other_weak_area`), `primary_quota_group` (`swe_behavior`/`taste_frontend_3d`). | tier labels, quota tag, effort tag |
| **Frozen raw-selection rubric** | `coder-behavior-rubric-v1.11-2026-12-30` in [docs/research/2026-12-30-coder-behavior-target-audit.md](docs/research/2026-12-30-coder-behavior-target-audit.md): single frozen gate/routing/quota/evidence rubric for the next raw selection/rebuild (v1.1 B36–B37 VCS/GitHub; v1.2 B38 docs/research; v1.3 B39–B40 compaction/safety/craft; v1.4 B41 production architecture/NFR; v1.5 B42 relation-aware exploration; v1.6 B43 creative synthesis; v1.7 knowledge-asymmetry; v1.8 strategic direction; v1.9 creative search-depth; v1.10 visual-reference grounding; v1.11 behavior-bottleneck evidence & benchmark provenance; v1.0–v1.10 superseded before use, never used for selection); no mid-pass edits; reopen only on developer decision or new evidence (→v1.12); manifest records `rubric_version`. | rolling selection rules, ad-hoc filter |
| **Behavior-bottleneck benchmark profile** | The 2026-12-30 public-profile evidence supporting **behavior-first focus**: strong reasoning/self-contained code signals vs weak long-horizon agentic/terminal/repo outcomes plus high token/time. Evidence snapshot, not causal proof; raw-capability/architecture ceiling remains. See [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md). | performance claim, leaderboard proof |
| **Benchmark-profile diagnostic** | Phase 5 diagnostic (plan §6.4 H9, v1.11): compare self-contained reasoning/code with long-horizon agentic/terminal/real-repo tasks, track tokens/time per success and failure taxonomy, label source/version/effort/harness; do not compare raw scores across benchmarks as one scale. | raw-score average, leaderboard comparison |
| **`swe_behavior`** | Primary quota group for real-project SWE/deep-codebase work and benchmark SWE-like tasks; SWE behavior coverage/eval also counts **`taste_frontend_3d`** trajectories (secondary). Not double-counted with Taste primary quota. | SWE category, behavior slice |
| **`taste_frontend_3d`** | Primary quota group for Frontend/3D/Taste/UX/UI work (benchmark packs and usable frontend real-project turns); teaches SWE behavior through design→plan→implement→verify/feedback but counts only in the Taste primary quota. | UI slice, frontend data, taste-only |
| **Benchmark log** | Collection benchmark session logged while Claude worked a benchmark prompt (Fable/Awwwards/Frontend/Underspecified/etc.). Under the 2026-12-29 policy these are **training data** for work behavior and weak areas; they must be tagged and are **not** held-out eval. | eval set, test set |
| **Tool-first** | Model behavior that calls tools to read files or run commands and checks real environment feedback instead of guessing or simulating execution inside `<think>`. | tool-spam, blind calling, no-think mode |
| **Recovery trajectory** | A sequence containing `is_error` from a tool followed by reading the real error, fixing the mistake, and verifying success (`call -> observe -> fix -> verify`). | happy-path sample, error dump |
| **Teacher logs** | Raw session logs of the teachers used as distillation input: Claude Code sessions (Fable 5.2, Opus 5.6, Opus 5.5), Antigravity sessions (Gemini 4, all real work) and generated Gemini Enterprise prose. The Claude Code part was `646` `.jsonl` files, `1,748.86 MB` on `2026-12-22`. | synthetic chats, scraped transcripts |
| **Base model** | `Qwen4-35B-A3B`, the reasoning model adapted via **LoRA adapter** training. | teacher model, student checkpoint |
| **Harness** | Execution runtime wrapping the model and providing real tools and error feedback — target harnesses are Deepseek Harness, OpenCode Browser, `Strata-xeno`, and `xeno-skills`. | wrapper script, prompt template |
| **LoRA adapter** | Low-rank parameter-efficient fine-tune attached to the **Base model** to iterate faster, lower VRAM usage, and preserve base reasoning. | full fine-tune, weight merge |
| **Hallucinated runtime** | Failure mode where the model fabricates command output or loops inside `<think>` without issuing a tool call to check reality. | creative output, verbose thinking |

## Data pipeline stages

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Audit** | Read-only streaming scan (`scripts/01_audit_logs.py`) measuring `record_types`, model versions, `thinking` text vs empty `signature`, base64 images, `compact` markers, oversized `tool_result`, `is_error`, and `mcp__*` tools. | cleanup pass, dry-run export |
| **Sanitize & Redact** | Pipeline stage dropping noise (`progress`, `file-history-snapshot`, base64 images), stripping API keys/tokens/credentials, and normalizing local machine paths (e.g. `C:\Users\xenod\...`). | anonymize-only, trimming |
| **Normalize** | Converting the `user`/`assistant`/`tool_use`/`tool_result`/`thinking` records of Claude Code and Antigravity into the `Qwen4-35B-A3B` chat template and tool-call schema. | reformat, flatten |
| **Compact boundary** | Session truncation/compaction marker inside long **Main sessions** used as a safe split point when segmenting to fit the target context window. | hard token cut, random slice |
| **Rebalance** | Project/domain weights that order the candidates of the selection (since #80 the **Session limit** and **Taught text per token** decide the proportions), so that Research/C++/CUDA logs (`mip-research` + `Dynamic-KVCache`, 81.0% of bytes) do not dominate general engineering logs (`OrionFX`, `Lynos`, `Agentic-Management`, `xeno-skills`). | dedup, downsampling-only |
| **Main session** | Top-level Claude Code session log (22 files, avg `32.47 MB`, max `264.73 MB` on `2026-12-22`), which requires segmentation at **Compact boundaries** or task boundaries. | parent prompt, full dump |
| **Subagent log** | Child agent session log (624 files, avg `1.66 MB` on `2026-12-22`), typically a focused single task. | worker cache, side log |

## Dataset selection

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Example** | One line of `train.jsonl` / `val.jsonl`: a window of a session with its messages, declared tools and `reasoning_effort`. | sample, row |
| **Slice** | The kind of an **Example**, decided by `_slice()` in `03`: `tool`, `recovery`, `planning`, `reasoning`, `trivial`, `language`. | bucket, category |
| **Tool-use example** | An **Example** of the slices `tool`, `recovery` or `planning`. The `recovery` slice holds a failed call and the turns after it, whether or not the fix was verified, so it is wider than a **Recovery trajectory**. | agentic sample |
| **Taught turn** | An assistant turn with `train: true`: the loss is computed on it. Every other turn is **untaught context**. | labelled turn |
| **Taught text per token** | Characters of the thinking, answer and calls (name and arguments) of an **Example**'s **Taught turns**, divided by its tokens (`min_taught_chars_per_token`, #80). | density |
| **Session limit** | At most `max_examples_per_session` **Tool-use examples** of one session, the ones with the most **Taught text per token** (#80). Not the older share of tokens per session (`max_session_share`). | session cap, 6% cap |
| **Protected model** | A model in `protected_models` (Fable 5.2, Opus 5.6, Opus 5.5): exempt from the per-prompt limit, the session share and the single-step cap, but under the **Session limit**. "Keep-All" in older notes means this, and no longer "every example is kept". | Keep-All |
| **Reasoning anchor** | A short reasoning problem answered by Opus 5.6 without tools, kept so that base reasoning does not regress. `_slice()` counts it in the `trivial` slice (an answer without tools and without thinking), not in `reasoning`: 108 of the 144 are in `processed_r2g_v3_1`. | qwen4-self |
| **Collection** | A named group of teacher sessions by how they were produced: Underspecified, Awwwards, Frontend, Creativity, SWE-Bench-Real, the Fable benchmark, or real work (Claude and Antigravity). | benchmark (for real work) |
| **Pool** | Every **Example** that `build_examples()` produced, before `assemble()` selects. The manifest's `left_out` counts what the rules of #80 and #86 removed from it. | candidate set |
| **Thinking model** | A model in `thinking_models` (`claude-*`): the only models whose thinking is taught (#86). | reasoning teacher |
| **Language data** | What a model outside `thinking_models` (Gemini 4) contributes: prose answers without tools, taught without thinking. Its **Tool-use examples** are left out of the set. | Gemini trajectories |

## Relationships

- **Teacher logs** from Claude Code consist of **Main sessions** and **Subagent logs**; Antigravity sessions are neither.
- A **Recovery trajectory** demonstrates **Tool-first** behavior when feedback comes from a **Harness**.
- **Audit** precedes **Sanitize & Redact**, which precedes **Normalize**, the translation of Opus 5.5 / Sonnet Thai thinking (`05 … apply`), the selection of **Examples** from the **Pool**, and session-level train/val splitting.
- Training attaches a **LoRA adapter** to the **Base model** to reduce **Hallucinated runtime** rate without stripping `<think>`.

## Flagged ambiguities

- **"tool-first" vs "always call tools"**: **Tool-first** means calling tools when ground truth requires inspecting files or running commands — reasoning regression checks ensure the model does not call tools unnecessarily on pure reasoning tasks.
- **"split"**: Always specify **session/task-level split** (for train/val export without data leakage) vs **Compact boundary segmentation** (splitting oversized **Main sessions** to fit context windows).
<!-- lang:end -->

<!-- lang:th -->
# Ubiquitous Language — คำศัพท์มาตรฐาน

อภิธานศัพท์มาตรฐานสำหรับ MinosFT เมื่อคำใดแสดงเป็น **ตัวหนา** ให้ใช้คำนั้นตรงตามที่เขียน
ใน code identifiers, คำอธิบาย PR, ชื่อ issue และบทสนทนาของทีม

## แนวคิดหลัก

| คำศัพท์ | ความหมาย | คำที่ควรหลีกเลี่ยง |
|------|-----------|-----------------|
| **SWE Full Stack** | กรอบรวมทางการของงาน developer จริงทั้งหมดใน MinosFT: fullstack/backend, database/data, UI/3D/game, kernel/systems, research code/experiments, ML engineering, repo merge/debug/test/refactor/CI/PR/release และ error recovery — UI/3D และ kernel/research เป็น **subdomain** ของ SWE Full Stack ไม่ใช่ non-SWE แยกต่างหาก; **Adaptive Thinking Tier Policy (2026-12-29):** primary quota แยกเป็น **`swe_behavior`** (~75–85% train tokens) และ **`taste_frontend_3d`** (~15–25% train tokens); SWE Full Stack ยังเป็น domain umbrella สำหรับ subdomain/density coverage และ Taste trajectories ยังนับใน SWE behavior coverage/eval; มีเพียง language/trivial/support prose ที่เป็น non-SWE | SWE-family, SWE umbrella, UI-vs-SWE, kernel-vs-SWE |
| **Adaptive Thinking Tier Policy** | นโยบาย canonical ที่ developer ยืนยัน (2026-12-29, [docs/research/adaptive-thinking-tier-policy.md](docs/research/adaptive-thinking-tier-policy.md)): Qwen4 คิดลึกเท่าที่งานต้องการ; Tier คือ task-demand **T0–T3 ต่อ assistant turn** พร้อม dynamic escalation/de-escalation; **effort เป็นเพดาน/ตัวกระตุ้น** ไม่ใช่ข้อบังคับ; ไม่ fix teacher model ต่อ Tier; benchmark logs เป็น training data สำหรับจุดอ่อน; held-out eval ใช้ชุดใหม่ภายนอก | fixed tier mapping, effort budget, thinking cap |
| **Task Tier (T0–T3)** | ป้าย task-demand รายเทิร์น: T0 direct/trivial, T1 routine/bounded, T2 complex-local/verify/error recovery, T3 deep/architecture/risky; ตัดสินจาก task + prompt + context/evidence โดยเก็บ model และ effort แยก และไม่ใช้เป็นตัวตัดสิน Tier | teacher tier, model tier, session tier |
| **Adaptive Thinking** | การคิดลึกตามความต้องการของงาน: คิดเท่าที่งานต้องใช้; **effort เป็นเพดาน/ตัวกระตุ้น** ไม่ใช่ข้อบังคับ; งานง่ายต้องคิดสั้นแม้ High/xHigh; forward-only, decision-complete; อยู่ใต้ **Adaptive Thinking Tier Policy** | fixed thinking budget, effort-driven verbosity, chain-of-thought length target |
| **Tier annotator** | ตัวติด label แบบ deterministic (`scripts/v5_distill/adaptive_tier.py`) ให้ curated examples ก่อนเทรน; ยังต้องมี manual audit ก่อน freeze | model tier picker, LLM judge |
| **Tier metadata fields** | `task_tier` (`T0`–`T3`), `tier_phase` (`initial_plan`/`execute`/`recover`), `tier_transition` (`escalate`/`de-escalate`/`none`), `tier_turns` (label ต่อ assistant turn), `effort`/`source_effort`/`effort_evidence` (`unknown` ได้), `source_kind` (`real_project`/`benchmark`), `benchmark_pack`, `task_family` (`swe_deep_codebase`/`taste_frontend_3d`/`other_weak_area`), `primary_quota_group` (`swe_behavior`/`taste_frontend_3d`) | tier labels, quota tag, effort tag |
| **Frozen raw-selection rubric** | `coder-behavior-rubric-v1.11-2026-12-30` ใน [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md): เกณฑ์เดียวที่ freeze แล้วสำหรับการคัด raw/rebuild รอบถัดไป (source/routing/evidence/quota + manual audit; v1.1 B36–B37 VCS/GitHub; v1.2 B38 docs/research; v1.3 B39–B40 compaction/safety/craft; v1.4 B41 production architecture/NFR; v1.5 B42 relation-aware exploration; v1.6 B43 creative synthesis; v1.7 knowledge-asymmetry; v1.8 strategic direction; v1.9 creative search-depth; v1.10 visual-reference grounding; v1.11 behavior-bottleneck evidence & benchmark provenance; v1.0–v1.10 supersede ก่อนใช้งาน และไม่เคยถูกใช้คัด); ห้ามแก้กลางรอบ เปิดใหม่เฉพาะ developer ตัดสินใจหรือมีหลักฐานใหม่ (→v1.12); manifest บันทึก `rubric_version` | กฎคัดแบบเปลี่ยนไปเรื่อย ๆ, filter ชั่วคราว |
| **Behavior-bottleneck benchmark profile** | หลักฐาน public profile 2026-12-30 ที่หนุน **behavior-first focus**: สัญญาณ reasoning/self-contained code แข็ง แต่ long-horizon agentic/terminal/repo อ่อนและใช้ token/time สูง; เป็น evidence snapshot ไม่ใช่ causal proof และยังมี raw-capability/architecture ceiling. ดู [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md). | performance claim, leaderboard proof |
| **Benchmark-profile diagnostic** | diagnostic ใน Phase 5 (plan §6.4 H9, v1.11): เทียบ self-contained reasoning/code กับ long-horizon agentic/terminal/real-repo, วัด tokens/time ต่อ success และ failure taxonomy, ระบุ source/version/effort/harness; ห้ามเทียบ raw score ข้าม benchmark เป็นสเกลเดียว. | raw-score average, leaderboard comparison |
| **`swe_behavior`** | primary quota group ของงาน real-project SWE/deep-codebase และ benchmark งาน SWE-like; SWE behavior coverage/eval นับ **`taste_frontend_3d`** trajectories เป็น secondary ด้วย; ไม่ double-count กับ Taste primary quota | SWE category, behavior slice |
| **`taste_frontend_3d`** | primary quota group ของงาน Frontend/3D/Taste/UX/UI (benchmark packs และ frontend real-project turns ที่ใช้ได้); สอน SWE behavior ผ่าน design→plan→implement→verify/feedback แต่นับเฉพาะ Taste primary quota | UI slice, frontend data, taste-only |
| **Benchmark log** | collection benchmark session ที่ Claude ทำงาน benchmark prompt (Fable/Awwwards/Frontend/Underspecified ฯลฯ); ตามนโยบาย 2026-12-29 เป็น **training data** สำหรับ work behavior และจุดอ่อน ต้องมี tag และ **ไม่ใช่** held-out eval | eval set, test set |
| **Tool-first** | พฤติกรรมที่โมเดลเรียกใช้ Tool เพื่ออ่านไฟล์หรือรันคำสั่งและตรวจผลจากสภาพแวดล้อมจริงแทนการเดาหรือจำลองผลรันเองใน `<think>` | tool-spam, blind calling, no-think mode |
| **Recovery trajectory** | ลำดับเหตุการณ์ที่มี `is_error` จาก Tool แล้วโมเดลอ่าน error จริง แก้ไข และตรวจยืนยันจนผ่าน (`call -> observe -> fix -> verify`) | happy-path sample, error dump |
| **Teacher logs** | ไฟล์ session logs ดิบของครูที่ใช้เป็นแหล่งข้อมูลสำหรับทำ distillation: session ของ Claude Code (Fable 5.2, Opus 5.6, Opus 5.5), session ของ Antigravity (Gemini 4 ซึ่งเป็นงานจริงทั้งหมด) และร้อยแก้วที่สร้างจาก Gemini Enterprise ส่วนของ Claude Code มี `646` ไฟล์ `.jsonl`, `1,748.86 MB` ณ `2026-12-22` | synthetic chats, scraped transcripts |
| **Base model** | `Qwen4-35B-A3B` ซึ่งเป็นโมเดลสาย reasoning ที่ถูกปรับพฤติกรรมด้วย **LoRA adapter** | teacher model, student checkpoint |
| **Harness** | ระบบรันไทม์ที่ห่อหุ้มโมเดลและส่งมอบ Tool กับ error feedback จริง — เป้าหมายคือ Deepseek Harness, OpenCode Browser, `Strata-xeno` และ `xeno-skills` | wrapper script, prompt template |
| **LoRA adapter** | การเทรนแบบ parameter-efficient ด้วย low-rank adapter ต่อบน **Base model** เพื่อให้วนรอบทดลองเร็ว ลด VRAM และคุมไม่ให้ความสามารถเดิมเสื่อม | full fine-tune, weight merge |
| **Hallucinated runtime** | ความผิดพลาดที่โมเดลจำลองผลรันคำสั่งเองหรือคิดวนใน `<think>` โดยไม่มี tool call คั่นเพื่อตรวจความจริง | creative output, verbose thinking |

## ขั้นตอนใน Data Pipeline

| คำศัพท์ | ความหมาย | คำที่ควรหลีกเลี่ยง |
|------|-----------|-----------------|
| **Audit** | การสตรีมสแกนแบบ read-only (`scripts/01_audit_logs.py`) เพื่อนับ `record_types`, รุ่นโมเดลจริง, `thinking` text เทียบ `signature` เปล่า, base64 images, `compact` markers, `tool_result` ยาวเกินเกณฑ์, `is_error` และ `mcp__*` tools | cleanup pass, dry-run export |
| **Sanitize & Redact** | ขั้นตอนตัด noise (`progress`, `file-history-snapshot`, base64 images) ล้าง API key/token/credential และแปลง local machine path (เช่น `C:\Users\xenod\...`) เป็น path กลาง | anonymize-only, trimming |
| **Normalize** | การแปลงโครงสร้าง `user`/`assistant`/`tool_use`/`tool_result`/`thinking` จาก Claude Code และ Antigravity เข้าสู่ chat template และ tool-call schema ของ `Qwen4-35B-A3B` | reformat, flatten |
| **Compact boundary** | เครื่องหมาย compaction ภายใน **Main sessions** ที่ยาว ใช้เป็นจุดหั่นอย่างปลอดภัยเพื่อให้เข้ากับ target context window | hard token cut, random slice |
| **Rebalance** | น้ำหนักของโปรเจกต์/โดเมนที่จัดลำดับผู้สมัครของการคัดเลือก (ตั้งแต่ #80 **Session limit** และ **Taught text per token** เป็นตัวกำหนดสัดส่วน) เพื่อไม่ให้สาย Research/C++/CUDA (`mip-research` + `Dynamic-KVCache`, 81.0% ของขนาดไฟล์) กลบโดเมนอื่น (`OrionFX`, `Lynos`, `Agentic-Management`, `xeno-skills`) | dedup, downsampling-only |
| **Main session** | ไฟล์ log ระดับบนสุดของ Claude Code (22 ไฟล์, เฉลี่ย `32.47 MB`, สูงสุด `264.73 MB` ณ `2026-12-22`) ซึ่งต้องหั่นตาม **Compact boundary** หรือ task boundary | parent prompt, full dump |
| **Subagent log** | ไฟล์ log ของ subagent (624 ไฟล์, เฉลี่ย `1.66 MB` ณ `2026-12-22`) ซึ่งมักจบเป็นงานเดี่ยวขอบเขตชัด | worker cache, side log |

## การคัดเลือกชุดข้อมูล

| คำศัพท์ | ความหมาย | คำที่ควรหลีกเลี่ยง |
|------|-----------|-----------------|
| **Example** | หนึ่งบรรทัดของ `train.jsonl` / `val.jsonl`: ช่วงหนึ่งของ session พร้อม messages, tool ที่ประกาศ และ `reasoning_effort` | sample, row |
| **Slice** | ชนิดของ **Example** ที่ `_slice()` ใน `03` ตัดสิน: `tool`, `recovery`, `planning`, `reasoning`, `trivial`, `language` | bucket, category |
| **Tool-use example** | **Example** ของ slice `tool`, `recovery` หรือ `planning` โดย slice `recovery` คือตัวอย่างที่มีคำสั่งล้มเหลวและเทิร์นหลังจากนั้น ไม่ว่าการแก้จะถูกตรวจยืนยันหรือไม่ จึงกว้างกว่า **Recovery trajectory** | agentic sample |
| **Taught turn** | เทิร์นของ assistant ที่มี `train: true`: loss ถูกคิดบนเทิร์นนี้ เทิร์นอื่นทั้งหมดเป็น **untaught context** | labelled turn |
| **Taught text per token** | จำนวนตัวอักษรของ thinking, คำตอบ และคำสั่ง (ชื่อและ arguments) ใน **Taught turns** ของ **Example** หารด้วยจำนวน tokens ของมัน (`min_taught_chars_per_token`, #80) | density |
| **Session limit** | **Tool-use examples** ของหนึ่ง session ไม่เกิน `max_examples_per_session` ตัว โดยเก็บตัวที่มี **Taught text per token** มากที่สุด (#80) ไม่ใช่สัดส่วน tokens ต่อ session แบบเดิม (`max_session_share`) | session cap, 6% cap |
| **Protected model** | โมเดลใน `protected_models` (Fable 5.2, Opus 5.6, Opus 5.5): ได้รับยกเว้นจากเพดานต่อ prompt, สัดส่วนต่อ session และ single-step cap แต่อยู่ใต้ **Session limit** คำว่า "Keep-All" ในบันทึกเก่าหมายถึงสิ่งนี้ และไม่ได้หมายถึง "เก็บทุกตัวอย่าง" อีกแล้ว | Keep-All |
| **Reasoning anchor** | โจทย์ reasoning สั้น ๆ ที่ Opus 5.6 ตอบโดยไม่ใช้ tool เก็บไว้เพื่อไม่ให้ reasoning พื้นฐานเสื่อม `_slice()` นับมันใน slice `trivial` (คำตอบที่ไม่มี tool และไม่มี thinking) ไม่ใช่ `reasoning`: 108 จาก 144 ข้ออยู่ใน `processed_r2g_v3_1` | qwen4-self |
| **Collection** | กลุ่มของ session ครูที่ตั้งชื่อตามวิธีที่มันถูกสร้าง: Underspecified, Awwwards, Frontend, Creativity, SWE-Bench-Real, Fable benchmark หรืองานจริง (Claude และ Antigravity) | benchmark (สำหรับงานจริง) |
| **Pool** | **Example** ทุกตัวที่ `build_examples()` สร้าง ก่อนที่ `assemble()` จะคัดเลือก ค่า `left_out` ใน manifest นับสิ่งที่กฎของ #80 และ #86 เอาออกจากมัน | candidate set |
| **Thinking model** | โมเดลใน `thinking_models` (`claude-*`): โมเดลกลุ่มเดียวที่ thinking ถูกสอน (#86) | reasoning teacher |
| **Language data** | สิ่งที่โมเดลนอก `thinking_models` (Gemini 4) ให้กับชุด: คำตอบร้อยแก้วที่ไม่มี tool ซึ่งถูกสอนโดยไม่มี thinking ส่วน **Tool-use example** ของมันถูกตัดออกจากชุด | Gemini trajectories |

## ความสัมพันธ์

- **Teacher logs** จาก Claude Code ประกอบด้วย **Main sessions** และ **Subagent logs** ส่วน session ของ Antigravity ไม่ใช่ทั้งสองอย่าง
- **Recovery trajectory** แสดงให้เห็นพฤติกรรม **Tool-first** เมื่อรับ feedback จาก **Harness**
- **Audit** ต้องทำก่อน **Sanitize & Redact** ซึ่งทำก่อน **Normalize**, การแปล thinking ภาษาไทยของ Opus 5.5 / Sonnet (`05 … apply`), การคัดเลือก **Examples** จาก **Pool** และการแยก `train`/`val` ระดับ session
- การเทรนติด **LoRA adapter** บน **Base model** เพื่อลดอัตรา **Hallucinated runtime** โดยไม่ตัด `<think>` ทิ้ง

## ข้อกำหนดที่อาจกำกวม

- **"tool-first" กับ "เรียก Tool ทุกครั้ง"**: **Tool-first** หมายถึงเรียก Tool เมื่อความจริงต้องอาศัยการตรวจไฟล์หรือรันคำสั่ง — ต้องมี reasoning regression check เพื่อให้แน่ใจว่าโมเดลไม่เรียก Tool พร่ำเพรื่อในงานใช้เหตุผลทั่วไป
- **"split"**: ต้องระบุให้ชัดเสมอว่าหมายถึง **การแยก train/val ระดับ session/task** (ป้องกัน data leakage) หรือ **การหั่น Main sessions ตาม Compact boundary** (ให้พอดีกับ context window)
<!-- lang:end -->

<!-- B42 addendum -->
**B42 relation-aware targeted exploration (added 2026-12-30, rubric v1.6):** build relation map → trace relevant cross-file chains → select files/lines with evidence → document alternatives/tradeoffs → edit/verify with lower tokens/noise; not read-all/whole-repo dumps; 4 tags `B42.map`, `B42.trace`, `B42.select`, `B42.tradeoff`; B42 8–12 thin-supply documented.

**B43 cross-domain creative synthesis (added 2026-12-30, rubric v1.6):** decompose a broad creative/3D/voxel brief into design questions; maintain explicit unknown/research queue (no guessing); synthesize researched cultural/aesthetic/technical constraints into a plan/tradeoffs; implement; verify multi-angle visual/console/FPS/interaction. Tags: `B43.decompose`, `B43.unknowns`, `B43.research`, `B43.plan`, `B43.verify`; 8–12 thin-supply documented.

**Knowledge-asymmetry (added 2026-12-30, rubric v1.7):** Frontier models can often answer from massive parametric knowledge; Qwen4-35B-A3B (limited active params ~3B) must compensate for ignorance with real retrieved data from all sources (web search, docs/source/tests, official/package docs, reference images, local files, tool experiments, memory/handoff) and explicit unknown queues. No-search frontier logs are not research positives for Qwen; research positives require actual research actions/verified citations; hidden eval includes knowledge-unknown tasks; routine/known tasks stay direct (no over-search); thin research-positive supply documented, never synthetic retrieval.

**Strategic direction addendum (2026-12-30, rubric v1.8):** Coding does not always need huge parameter counts; **raw capability + work discipline + high-efficiency workflow** are primary. Moderate core knowledge (algorithms/logic/software engineering concepts) suffices; out-of-weight knowledge is compensated by **search/retrieval from all sources**. v1.7's “limited active params ⇒ search” must not mean search replaces capability/workflow: do not over-search known/core coding tasks, under-search unknown facts, use search as a crutch for weak coding/planning/verification, or pursue encyclopedic knowledge. Eval adds held-out raw-capability (algorithm/logic/coding) + workflow efficiency + closed-book reasoning/knowledge guardrail (GPQA is Google-proof scientific reasoning, not retrieval) + search-enabled knowledge-unknown tasks. v1.8 supersedes v1.7 (v1.0–v1.7 never used); active B1–B43 unchanged. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Creative search-depth addendum (2026-12-30, rubric v1.9):** In creative/3D/voxel work, search is allowed and **should** be used: Qwen4-35B weight knowledge may give coarse landmark/general facts but not fine detail/form/setting; extrapolate from the prompt how much/what to search; identify subject/landmark; search fine detail + setting/context beyond weights; curate coherent complementary iconic elements (torii/lake/mountain/Japanese weather/temples/gassho-zukuri/ryokan/tea house/Japanese house/bonsai) matched to subject — not random clutter; adaptive search budget (not none/endless); cite/verify. B43 adds `B43.identify`/`scope`/`detail`/`curate`; no-search frontier voxel logs remain plan/visual-verify only, not research positives; B43 8–12 thin-supply; v1.9 supersedes v1.8 (v1.0–v1.8 never used). See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

**Visual-reference grounding addendum (2026-12-30, rubric v1.10):** Frontier creative/3D detail comes from fine detail in weights; Qwen4-35B often renders bare shapes (rough shape known, detail missing), while its strong pure reasoning can exploit real references. Creative/3D/voxel search must include **real visual references** (images/photos/assets — not text only), actually view/analyze them (image search/read_image/browser/contact sheets), extract detail (silhouette/proportion/ornament/surface texture/material/color/lighting/context), transfer into voxel/3D under budget, compare render-vs-reference and iterate; cite/license; no fabricated refs. B43 adds `B43.visual_refs`/`B43.surface_detail`; no-search frontier voxel logs are not visual-research positives; v1.10 supersedes v1.9 (v1.0–v1.9 never used); B43 8–12 thin-supply. See [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).

<!-- lang:en -->
**Behavior-bottleneck benchmark evidence addendum (2026-12-30, rubric v1.11):** Verified public profile — DeepSWE `61.8`/NL2Repo `51.7`; SWE-rebench `29.7%` resolved (pass@3 `49.0%`, `29.9M` tokens/problem); FrontierCode `16.1%`; Terminal-Bench `21.2` vendor / `21.7` AA; LiveBench 2.0 Agentic `24.7`, Coding `53.1`, Reasoning `75.8`, Research `77.5`; AA `278k` output tokens and `49.6` min/task at xhigh — supports **behavior-first focus** because behavior/long-horizon execution is the main bottleneck in the available data. GPQA is a closed-book scientific-reasoning guardrail (Google-proof, not retrieval); LiveBench Coding `77.8` and supplied AIME/Furniture Assembly/Physical Engineering's Last Exam/FrontierMath/CritPt/Mystery/Chess figures are unverified/not used; raw-capability/architecture ceiling remains. No new target (B1–B43); v1.11 supersedes v1.10 (v1.0–v1.10 never used). See [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md) and [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
<!-- lang:end -->

<!-- lang:th -->
**Behavior-bottleneck benchmark evidence addendum (2026-12-30, rubric v1.11):** public profile ที่ตรวจแล้ว — DeepSWE `61.8`/NL2Repo `51.7`; SWE-rebench `29.7%` resolved (pass@3 `49.0%`, `29.9M` tokens/problem); FrontierCode `16.1%`; Terminal-Bench `21.2` vendor / `21.7` AA; LiveBench 2.0 Agentic `24.7`, Coding `53.1`, Reasoning `75.8`, Research `77.5`; AA `278k` output tokens และ `49.6` min/task ที่ xhigh — หนุน **behavior-first focus** เพราะ behavior/long-horizon execution เป็นคอขวดหลักในข้อมูลที่มีอยู่. GPQA เป็น closed-book scientific-reasoning guardrail (Google-proof ไม่ใช่ retrieval); LiveBench Coding `77.8` และตัวเลข AIME/Furniture Assembly/Physical Engineering's Last Exam/FrontierMath/CritPt/Mystery/Chess ที่ได้รับมาเป็น unverified/ไม่ได้ใช้; ยังมี raw-capability/architecture ceiling. ไม่มี target ใหม่ (B1–B43); v1.11 supersedes v1.10 (v1.0–v1.10 ไม่เคยถูกใช้). ดู [evidence note](docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md) และ [audit report](docs/research/2026-12-30-coder-behavior-target-audit.md).
<!-- lang:end -->
