# Project Knowledge: Claude-Referenced Behavior vs Base `Qwen4-35B-A3B` — Master Behavioral Taxonomy (2026-12-29; Gemini 4/Codex as comparison references)

- **สถานะ:** `CANONICAL_KNOWLEDGE` (Single Source of Truth สำหรับเปรียบเทียบพฤติกรรม Claude-referenced กับ Base `Qwen4-35B-A3B`; Gemini 4/Codex เป็น comparison reference เท่านั้น)
- **ขอบเขตข้อมูลจริงที่ใช้ยืนยัน (Zero Guessing):**
  - **Claude:** `58,513` turns ใน `full_normalized_v7_translated.jsonl` (`Opus 5.6`, `Fable 5.2`, `Opus 5.5`, `Sonnet`) + `70,245` steps ใน `data/analysis/claude_logs/`
  - **Gemini 4:** `3,615` tool turns (`Neon/Argon`) ใน `v7` + `151` prose replies ใน `gemini_enterprise`
  - **Codex / GPT-5.x (Read-Only Reference):** `426` sessions / `22,207` turns / `355` final replies ใน `full_normalized_v3.jsonl`
  - **Base `Qwen4-35B-A3B`:** `10` DSH sessions / `661` steps / `974` tool calls (`data/analysis/qwen4_logs/`) + Official Model Card & Artificial Analysis
- **หลักฐานต้นทาง:**
  - `docs/reports/2026-12-28-claude-vs-qwen4-behavioral-audit-report.md` (8-subagent audit & corrections)
  - `docs/reports/2026-12-29-qwen4-inefficiency-expanded-audit.md` (expanded `B13–B23` audit)
  - `docs/superpowers/plans/2026-12-29-v5.2-behavioral-sft-plan.md` (`v5.2` execution plan, `B1–B40`)
  - [2026-12-30 Coder behavior target audit](2026-12-30-coder-behavior-target-audit.md) (`B26–B40` + extensions + frozen raw-selection rubric v1.3; v1.1 VCS/GitHub addendum B36–B37; v1.2 docs/research addendum B38; v1.3 compaction/safety/craft addendum B39–B40)
  - `Obsidian-MinosFT/project/frontier-vs-qwen4-behavioral-gaps.md` (team memory)

> **หลักการสำคัญ (ทำไมไม่ Overfit):** ตารางทั้ง 28 ข้อด้านล่างคือ **นิสัยการทำงานและสไตล์การสื่อสารที่ยึด Claude (Opus 5.6 / Fable 5.2 / Opus 5.5) เป็นเป้าหมาย (Claude-referenced Execution & Communication Policy)** ไม่ใช่การท่องจำโค้ดหรือความรู้เฉพาะ repo — คอลัมน์ Gemini 4 & Codex เป็นเพียงตัวเทียบ (comparison reference only) ว่าพฤติกรรมของ Claude เหมือนหรือต่างจากอีกสองค่ายแค่ไหน ไม่ใช่ teacher/target และไม่นำมาหาค่าเฉลี่ยเป็นเป้าหมาย — Base `Qwen4-35B-A3B` (active ~3B) มีความรู้ดิบสูงอยู่แล้ว (`DeepSWE 61.8`, `GPQA 86.9`, `APEX-Agents 59.0`) แต่ถูกฉุดด้วยนิสัยเสียจน **ช้า 3.55× (`49.7` vs `14.0` min/task)**, **พ่น token 3.17× (`278k` tok/task)**, **Organization `7/100`**, **Terminal-Bench `21.2`**, และ **FrontierCode `16.1`**

> **Source roles (2026-12-29):** **Claude** (Opus 5.6 / Fable 5.2 / Opus 5.5) is the behavioral/thinking target. **Fable 5.2 and Opus 5.6** also contribute **language/explanatory prose** (coding explanations, tradeoffs, specialized communication) to the language/support slice. **Gemini 4** contributes language/elegance prose only (no thinking, no behavioral tool-use examples). **Gemini 4 and Codex** are comparison references only — never behavioral teachers, target sources, or averages.

> **Adaptive Thinking Tier Policy update (2026-12-29 — [canonical report](adaptive-thinking-tier-policy.md)):** fixed teacher-model-to-Tier mapping, benchmark exclusion, and the old combined Taste/SWE quota are superseded. Tier is task-demand **T0–T3 per assistant turn** (task + prompt + context/evidence) with dynamic escalation/de-escalation; **effort is a ceiling/trigger**, so easy tasks stay short even at High/xHigh; no model is fixed to a Tier; collection benchmark logs are training data for work behavior and weak areas (not held-out eval); SWE and Taste use separate primary quotas. The behavioral invariants below remain valid targets; detailed policy lives only in the canonical report. The 2026-12-30 Coder behavior gap audit adds B26–B40 + extension clauses + frozen raw-selection rubric v1.3; these are outside the original 28 invariants and are specified in that audit report/plan.

---

## ตารางที่ 1: SWE Execution & Debugging (19 ข้อ — #1–#16 และ #26–#28)

| # | นิสัยของ Claude (reference target) | Claude (`Opus 5.6` / `Fable 5.2` / `Opus 5.5`) | Gemini 4 & Codex (Ref) | Base `Qwen4-35B-A3B` | Map แผน `v5.2` | ROI / หมายเหตุ |
|---:|---|---|---|---|---|---|
| **1** | **Explore-Before-Plan & Inspect ก่อน Edit แรก** | Turn-1 inspect **90.6 / 94.6 / 93.2%**; Inspect ก่อน edit แรก **95.4 / 96.3 / 95.1%** | Gemini Turn-1 inspect **88.6%**, pre-edit **100%**; Codex pre-edit **97.3%** | Strict `read`/`grep` ก่อน `write` แรก **1/9 (~11%)**; Turn-1 เผา **80.6k–354.3k chars** | `B2`, `B12` | **P0** (เฉพาะงานที่มี state/repo; ไม่บังคับอ่าน README บน greenfield ว่าง) |
| **2** | **Measure, Don't Simulate (วัดจริงแทนมโนในหัว)** | `?`/1k think **0.01 / 0.02 / 0.00**; คำเดา/1k **0.09 / 0.04 / 0.01**; เขียน `/tmp` probe script ทดลองจริง | Gemini `?` **0.00**, conj **0.00**; Codex `?` **0.02**, conj **0.05** | `?`/1k **2.99 (150–300×!)**; คำเดา **0.75/1k**; Mental sim **60.1%** ของ thinking (1.29M chars) | `B1`, `B2`, `B17`, `B19` | **P0** — คอขวดใหญ่สุดที่ทำให้ Qwen4 ช้า 3.55× |
| **3** | **Adaptive Thinking Allocation (คิดหนักให้ถูกจุด)** | Opus 5.6 คิดหน้า `edit` **91.6%** (med 696c) vs `inspect` **52.8%** (med **120c**); Fable **88.8%** vs **46.2%** | — *(Codex headline-only; Gemini summarized)* | หน้า `read/grep` med **1,352c** (max **13,379c** ก่อน `grep` ตัวเดียว; broad read-only med 741c) ≈ หน้า `write/edit` med **1,356c** | `B1` | **P0** — สอนคิดสั้นก่อน routine read แต่**ห้ามบีบ** complex edit/recovery (กัน `dymoo` clipping) |
| **4** | **Situational File Editing + Same-Turn Chained Verify** | `Write` **98.6%** OK (**15.6%** sibling verify); `Edit` **96.9%** OK (**27.1%** sibling verify); `Bash python_patch` 4,760 calls **97.0%** exit OK / **70.4%** same-cmd verify; `sed -i` 1,619 calls **96.6%** / **67.3%** verify; `cat <<'EOF'` 4,787 calls (**57.2%** `/tmp` probe) | Gemini ใช้ `replace_file_content` / `write_file`; Codex ใช้ `apply_patch` / `exec` | แยก edit → build → read คนละ turn; คิดหน้า `write/edit` p90 **14,759c** (max **135,931c**) | `B4` (`unteach_bash_file_writes: false`) | **P0** — อย่าแบน Bash edit แบบเหมา (ทำลาย 45.8% ของ v5 / 57.8% ของ Opus 5.6); ระวัง heredoc/CRLF บน Windows pwsh |
| **5** | **Parallel Tool Batching (~50% ในรุ่นใหม่)** | Opus 5.6 **51.8%** (`Harness 57.7%`, 2.05 TC/t); Fable **32.1%**; Opus 5.5 **7.6%** | Gemini 4 **47.7%**; Codex **0%** ระดับ tool-call *(batch ใน `exec` `Promise.allSettled`)* | **23.8%** overall; แต่ตอน verify/debug ยิงทีละ 1 call ถึง **93.7%** | `B9` | **P0** — สอน batch 2–4 reads/checks; อย่า fan-out 5–6 writes พร้อมกันบน active 3B |
| **6** | **Context-Window Hygiene (อ่านแคบ+กรองผล)** | Opus 5.5 ranged `Read` **51.0%**; Opus 5.6 filter pipe **2.0/turn**; Opus 5.5 **0.82/turn** | Gemini ranged `Read` **62.9%**; Codex text ผ่าน `exec` | `read+grep` รวมกันแค่ **3.0%** ของ 974 calls; context โตถึง 319k / ส่งซ้ำสะสม **103M tok** | `B11` | **P1** — Conditional สำหรับงานใน repo ที่มีอยู่ |
| **7** | **Silent Mid-Task Execution (เงียบแล้วทำ)** | Silent action turns: **85.7 / 83.7 / 89.6%** | Gemini **98.0%**; Codex merged **93.7%** | Silent **54.8%**; `think:visible = 29.83×`; Output **278k tok/task (3.17× verbose)** | `B1` | **P0** — ลด token เวิ่นเว้อใน `<think>` โดยไม่ตัดรายงานผลตอนจบ |
| **8** | **Strict Tool Schema & One-Shot Pivot (เด่นฝั่ง Claude)** | Error **6.84 / 4.49 / 5.95%**; repeat-fail **0.13 / 1.61 / 3.01%** (Opus 5.6 **0.13%!**); 1-shot **82.0 / 87.1 / 85.0%** | Gemini err **3.18%** แต่ repeat-fail **10.97%**; Codex err **9.52%**, repeat **3.79%** | Error **10.16%** (99/974); **16 string-bool `"True"` calls** (6 ครั้งตั้งใจแก้แล้วแต่ยังส่ง `"True"` ซ้ำ); repeat-fail **12.1%**; 1-shot **76.8%** | `B3` | **P0** — จุดที่ทิ้งขาดจริงๆ คือเทียบกับ **Claude** (Codex err & Gemini repeat-fail ใกล้ Qwen4) |
| **9** | **Git State Self-Audit (`git diff`/`status`)** | Real-project edit sessions: **Opus 5.6 96.8%**, **Opus 5.5 93.2%** *(Fable 3.6% = benchmark artifact; real edit 1/2)* | Gemini **100%**; Codex **75.2%** | **0/9 build sessions** เช็ค git (`1/974` ใน Aether Q&A) → file-state drift, ลบ comment เอง, path typo | `B8` | **P0** — ใช้ได้ทุก OS ในงาน repo จริง |
| **10** | **Verification Honesty & ภาษาไทยสะอาด** | รายงานข้อจำกัด/check ที่ยังไม่รันตรงๆ; Thai foreign leak: Fable **0.0%**, Opus 5.6 **2.8%** | Gemini Thai leak **4.2%** | 14 claims: 11S / 2P / 1U + 1 omitted (`VP2` เคลม "no console errors" หลังพัง 3 รอบ, `Aether` ซ่อน sticky `-70`); Thai leak **30.3–58.6%** | `B7`, `B13` | **P0** — Re-run check หลังแก้สุดท้าย + เปิดเผย check ที่ไม่ผ่านตรงๆ |
| **11** | **Zero Self-Inflicted Edit Churn & No Redundant Re-Reads** | 3+ consec edits ไฟล์เดิม **0.0%** (Fable & Opus 5.6), 10.3% (Opus 5.5); full-file code re-read ซ้ำ **1.5%** (Opus 5.5); `Edit` `old_string` med **54–119c** | Gemini full code re-read **4.2%**, churn 15.4%; Codex churn **0.0%** | หลัง rewrite ใหญ่ 46KB ตามซ่อม `edit` **14 ครั้งติด** (`VP3 T2S4`) + อ่านไฟล์/รูปเดิมซ้ำๆ (`JP2 T1S40/56`, `Aether`) | `B4`, `B8` | **P0** — ตัดวงจร "แก้พังเอง → ตามซ่อม 14 รอบ → ระแวงอ่านซ้ำ" |
| **12** | **Early Precondition Check (`T0–T2`) & Fail-Fast Verify** | Env/git precheck T0–T2: Opus 5.6 **95.9%**, Fable **83.9%**, Opus 5.5 **68.5%**; 1st edit→verify med **2–3 turns** | Gemini precheck **37.1%**, 1st verify **3 turns** | เจอ env/port error ช้า (`VP2 T1S10–14` เดา path 5 turn ทั้งที่ port 8765 ชน `node.exe`) | `B4`, `B14`, `B16` | **P1** — ตรวจสถานะ/repro ก่อนลงมือแก้ |
| **13** | **Zero Bloated Solo-`TodoWrite` Turns** | **0.00%** (`0` bloated ≥3k think ใน 54,604 turns!) | Codex **0.00%** (`0`); Gemini **0.80%** (`0` bloated) | **4 เทิร์นยักษ์** จบแค่ `todo_write` เผารวม **219k chars** (`JP2 137k`, `VP3 41k`, `Synapse 23k`, `Aether 18k`) | `B1` | **P0** — หยุด paralysis หน้า `todo_write` |
| **14** | **Decisive Default บนโจทย์สั้น/Underspecified (`≤220c`)** | **40 / 40 (`100.0%`)** ลงมือทันที `0%` ถามย้อนจุกจิก (`Opus 5.6 32/32`, `Opus 5.5 7/7`, `Fable 1/1`) | Codex **12 / 12 (`100.0%`)** | เปลี่ยนโจทย์สั้นเป็น architectural monologue **30k–137k chars** | `B1`, `B23` *(ยังไม่แยกชื่อ)* | **P1** — สร้างชิ้นแรกที่จับต้องได้แล้ว iterate จากของจริง |
| **15** | **Light Delta-Only Turn-2+ Follow-Ups** | ลงมือทันที **70–78%**; med thinking Opus 5.5 **167c**, Opus 5.6 **306c**, Fable **1,046c** | Codex med **38c**; Gemini med **430c** | `VP3 T2S1` เผา **40,781 chars (133× Opus 5.6!)** แปลโจทย์ไทยแล้ว rewrite ทั้งไฟล์ 47KB | `B1`, `B4` *(ยังไม่แยกชื่อ)* | **P0** — งานแก้นิดเดียวต้องทำ delta ไม่ใช่ re-plan ทั้งระบบ |
| **16** | **Visual Critique Loop + Pre-Close Gate + No 3+ Error Streaks** | Visual `Img→Fix→ReImg`: Opus 5.6 **91.1%**, Fable **90.9%**; Pre-close verify (3 tool turns ท้าย): **68.6 / 64.3 / 48.1%**; 3+ err streak **5.0 / 0.0 / 3.7%** | Gemini 3+ err streak **0.0%**; Codex **0.2%** | ปิดงานโดยไม่ re-verify หลังแก้ท้าย (`Nocturne`); พังติดกัน 3–4 รอบใน **40%+** ของ session (`Forma`, `Synapse`, `VP2`, `VP3`) | `B3`, `B6`, `B7`, `B23` | **P1** — รักษาจุดแข็ง visual ของ Qwen4 แล้วปิดท้ายด้วย final check เสมอ |
| **26** | **Verification-Gated Incremental Slicing *(Deepseek Audit)*** | จำนวน edits ก่อน verify แรก: **median 1** (mean 2.0, p90 **3**, p95 5) | — | Mutating calls ก่อน verify แรก: **median 7** (mean **12.0**, p90 **32**; Aether 33, Frontend 32, Synapse 19) | `B2`, `B4` | **P0 (ROI สูงมาก)** — แก้ชิ้นเล็ก → verify → ค่อยทำชิ้นถัดไป |
| **27** | **Large-Write Verify Gate (`≥10KB`) *(Deepseek Audit)*** | หลัง write ≥10KB verify ก่อน edit ถัดไป **66.0%** (`Opus 5.5 81.0%`, `Fable 51.7%`, `Opus 5.6 34.6%`) | — | Verify ก่อน edit ถัดไปแค่ **26.3% (`5/19`)** — ไม่ใช่เขียนใหญ่กว่า Fable แต่**ปล่อยไม่เช็ค** | `B4` | **P0** — เขียนไฟล์ใหญ่ได้ แต่ต้องรันตรวจทันทีก่อนแก้ต่อ |
| **28** | **Parallel Composition *(Deepseek Audit)*** | Broad Claude multi-tool: **all-verify 29.8%**, edit-mixed 15.1%, all-read 7.0%, all-edit **3.8%** *(Task-matched UI: all-read 51.7–57.5%, read+verify 6.1–6.6%, all-edit 1.1–2.0%)* | Gemini 4 batch reads/checks พร้อมกัน | Multi-call steps: **all-edit 64.3–65.2%**, all-read **0.6–9.6%**, read+verify **0–3.2%** | `B9` | **P0** — เปลี่ยนจาก batch `write` รัวๆ เป็น batch `read` / `read+verify` / `edit+verify` |

---

## ตารางที่ 2: Shell & Tool Engineering Craft (4 ข้อ — #17–#20)

| # | นิสัยงานช่างของ Claude (reference target) | Claude (`Opus 5.6` / `Fable 5.2` / `Opus 5.5`) | Gemini 4 & Codex (Ref) | Base `Qwen4-35B-A3B` | Map แผน `v5.2` | หมายเหตุ OS / Harness |
|---:|---|---|---|---|---|---|
| **17** | **Scoped Inner-Loop Test & Scoped `git diff`** | Scoped test: Opus 5.5 **62.2%** (`1,313/2,110`); Scoped `git diff` (`--`/`--stat`/`-U0`): Opus 5.6 **80.0%** (`1,787/2,234`), Opus 5.5 **32.1%** | Gemini scoped test **58.1%**; Codex scoped diff **41.3%** | ไม่ค่อย scope diff / test (`0` test-framework runs ใน 201 pwsh) | `B5`, `B8`, `B18` | ใช้ได้ทุก OS — รันเฉพาะไฟล์ที่เกี่ยวระหว่าง debug |
| **18** | **Surgical Output Slicing** (`sed -n`, `grep -n/-C`, `head`/`tail`, `git log -n`) | Opus 5.5 **64.5%** (`35,843` shell calls), Opus 5.6 **59.1%** (`17,221`), Fable **34.0%** | Gemini 5.6% *(ใช้ `read_file` ranged 62.9% แทน)*; Codex 4.9% | แทบไม่ slice output | `B11` | บน Windows pwsh ใช้ `Select-String` / `Select-Object -First/-Last` |
| **19** | **Machine-Clean CLI Extraction** (`--jq`, `--json`, `--oneline`, `--stat`, `python -c` JSON) | Opus 5.5 **20.8%** (`7,453` calls), Opus 5.6 **13.2%** (`2,270`) | Gemini **20.8%** (เท่า Opus 5.5 เป๊ะ!); Codex **11.0%** | ดึง raw human log มาอ่าน | `B11` *(ยังไม่แยกชื่อ)* | ลด context bloat และลดการอ่านผลผิด |
| **20** | **Defensive Shell & Explicit Git Staging** | `2>&1`: Fable **37.6%**, Opus 5.5 **21.0%**, Opus 5.6 **13.5%**; quick lint (`ruff`/`biome`/`tsc`/`node --check`): Opus 5.5 **11.6%**; `git -C` **1,127×**; explicit `git add <file>` **53–58%** | Gemini `2>&1` **8.3%**, `git -C` **113×**, explicit `git add` **57.7%**; Codex explicit `git add` **60.0%** | ไม่ค่อยเช็ค syntax/lint ทันที; ใช้ `$LASTEXITCODE` 50% sessions | `B5`, `B6`, `B8` | `&&` fail-fast เป็นสไตล์ Claude/Bash (Gemini 2.8%, Codex 0.7%) — บน pwsh ใช้ `$LASTEXITCODE` / `; if ($LASTEXITCODE -ne 0)` |

---

## ตารางที่ 3: General Style & Communication (5 ข้อ — #21–#25, ใช้ได้กับทุกงาน 100%)

| # | นิสัย General Style ของ Claude (reference target) | Claude (`Fable` / `Opus 5.6` / `Opus 5.5`) | Gemini 4 & Codex (Ref) | Base `Qwen4-35B-A3B` | Map แผน `v5.2` | ความสำคัญ |
|---:|---|---|---|---|---|---|
| **21** | **Zero-Sycophancy Opening** (เข้าเนื้อหาเลย ไม่ติดอวย) | **100.0%** (`297/297`: 0 sycophancy) | Gemini **100.0%** (`29/29`); Codex **100.0%** (`355/355`) → รวม **681/681** | ต้องกันไม่ให้ติดจาก pre-4 Gemini (`FLATTERY_RE`) | Support slice *(ควรระบุชัด)* | **P1** (General Style) |
| **22** | **Zero Chatbot-Filler Closing** (จบคมเมื่อหมดเนื้อหา) | **100.0%** (`297/297`: 0 filler closing) | Gemini **100.0%**; Codex **100.0%** → รวม **681/681** | ต้องกันไม่ให้ติดคำปิดท้ายราคาถูก | Support slice *(ควรระบุชัด)* | **P1** (General Style) |
| **23** | **BLUF Direct Start (Pure Prose / Q&A)** | Opus 5.6 **100.0%** (`11/11`) | Gemini Enterprise **100.0%** (`151/151`); Codex **100.0%** (`16/16`) → รวม **178/178** | ชอบเกริ่นน้ำ / อ้อมค้อม | Support slice *(ควรระบุชัด)* | **P1** (General Style) |
| **24** | **Structured Scannability & Exact Citations** | MD ≥400c: Fable **100%**, Opus 5.6 **98.4%**; Backticks **74.5–100%**; SHA/`:line`/`func()` **25–30%** | Gemini MD **81.0%**, backticks **82.8%**, exact ref **60.0%**; Codex MD **76.1%**, exact ref **57.0%** | PersonalityBench **Organization 7/100**; final test/number cite **1/9 (11%)** | `B13` *(ควรเพิ่ม MD structure)* | **P0/P1** |
| **25** | **Proportional Effort & Explicit Caveats** | Opus 5.6: โจทย์สั้น `≤150c` → med **137c** vs งานใหญ่ `≥800c` → **1,968c**; explicit caveats **13–28%** | Gemini caveats **10.3%**; Codex **18.0%** | คิด/ตอบยาวไม่สมสัดส่วนงาน; caveat แค่ **3/9** (vs Fable-front 14/19) | `B7`, `B13` | **P0/P1** |

---

## ตารางที่ 4: Negative Evidence — สิ่งที่ **ห้าม** ถือเป็น Gap ของ Qwen4 (เก่งอยู่แล้ว / Artifact)

| พฤติกรรมที่ดูเหมือนจะเป็น Gap | หลักฐานวัดจริง (Deepseek Audit) | คำตัดสินสำหรับ Dataset |
|---|---|---|
| **Browser / Visual Iteration** | Qwen4 **90% sessions** (`168` browse, `62` `read_image`) vs Claude 0.3–3.6%, Gemini 10.5% | **รักษาไว้** (แค่ลด thinking ก่อนดูรูป) |
| **Raw Verify Cadence & Cleanup** | Qwen4 verify **42.6%** steps (70% sessions), cleanup **85.7%**, runtime diagnostics **70%** | **รักษาไว้** — อย่าสอน "always kill dev server" |
| **ขนาดไฟล์ที่ Write (Big-Bang Write)** | Fable write ≥10KB **92.9%** (med 9.2KB) ใหญ่กว่า Qwen4 (90%, med 2.2KB) | **อย่าห้ามเขียนไฟล์ใหญ่** — สอน **verify ทันทีหลัง write (#27)** แทน |
| **Todo Planning Tool** | Claude ใช้ todo **0.0%** ทุกตัว vs Qwen4 **50%** | **อย่าสอนใช้ todo เพิ่ม** — แก้ solo-todo paralysis **(#13)** แทน |
| **Final File Mention** | Qwen4 mention real file **80%** สูงกว่า Opus 5.6 (63%) / Gemini (57%) | จุดอ่อนคือ **ความซื่อสัตย์ของผลตรวจ (#10)** ไม่ใช่การเอ่ยชื่อไฟล์ |
| **Fail-Fast Bash `&&` / Post-Edit Read-Back / Subagent Orchestration** | `&&` เป็น Claude-only (Gemini 2.8%, Codex 0.7%); subagent `Agent`/`Workflow` เป็น multi-agent harness | **อย่าสอน subagent orchestration** เป็นนิสัย single-agent; pwsh ใช้ `$LASTEXITCODE` |

---

## ตารางที่ 5: บทเรียน Pipeline Guardrails (กันคัดเพชรทิ้งซ้ำในอนาคต)

| กฎ / จุดเสี่ยง | ความเสียหายจริงที่วัดได้ | การแก้ไขที่ล็อกไว้ใน `v5.2` |
|---|---|---|
| `unteach_bash_file_writes: true` | Mask **896 / 1,957 taught thinking turns (45.8%)** ใน v5 (**Opus 5.6 หาย 57.8%**, Fable 39.0%, 166 examples หมด thinking) และนับ read-only `python -c` probe เป็น hack | **DISABLE** (`false`); แยก repo-mutating write ออกจาก read-only probe |
| `min_taught_chars_per_token: 0.3` | Post-process ทิ้ง **86 thinking examples (`2.0M tokens = 16.1%`)** ให้ต่ำกว่า 0.3 — full rebuild จะลบทิ้งทั้งหมด | ลด threshold (`0.10–0.15`) สำหรับ thinking/image + เรียง thinking-preferred ก่อน cap + re-check หลัง post-process |
| `readonly_think_chars: 1600` | **36 / 51** turns ที่โดนตัดคือ **`picture_read` อ่าน 3–8 screenshot พร้อมกัน** (visual diagnosis ลึก) | ยกเว้น `picture_read` / multi-read (`>=2` calls) / `xhigh` |
| `gates.py` False Positives | `SELF_CHECK_RE` จับคำนาม `"wait"` 7/7; `overlong_for_routine_action` (`command>1000`) พัง 8 accepted Narze-184; `META_LEAK_RE` จับ `"Claude glass"` / `"stage 1/2/3"` | ปรับ regex & cap เฉพาะ simple read-only, pin gate version, แก้ `session_id` collision |
| `VERIFY_RE` & `template_tag` & `guessed_path` | `VERIFY_RE` พลาด `cmake`/`ninja`/`nvcc`/`biome`/`eslint`/`build-*.bat`; `template_tag` ตัดทั้ง turn เมื่อ `grep` หา `</think>` ใน tool args; `guessed_path` ตัด `./tmp_work/*.output` | ขยาย `VERIFY_RE`, escape tag ใน tool args โดยไม่ fail turn, ยกเว้น temp/scratch paths |


---

## Coverage and source-role notes (2026-12-29)

- Plan **B10** (scope confirmation/portability), **B15** (defensive error handling), **B20** (negative control), **B21** (checkpoint/handoff) and **B22** (acceptance trace) have no row in this taxonomy; they remain separate plan/audit targets and need their own Claude-referenced baseline before being treated as taxonomy-complete.
- **#14** (Decisive Default), **#15** (Light Delta-Only follow-ups) and **#19** (Machine-Clean CLI Extraction) now map to extension tags `B10.default`, `B24.delta`, `B11.cli` (plan §2.1/§2.5; definitions/metrics in the 2026-12-30 audit report).
- **#21–#23** (Zero-Sycophancy Opening, Zero Chatbot-Filler Closing, BLUF Direct Start) apply to every reply, not only a support slice; **B32** now owns them; **#24** Markdown/backtick/exact-citation measurement and **#25** task-size ratio/proportional effort are B32 metrics.
- Gemini 4 and Codex values in this file are comparator evidence only; do not use them as training sources or average them into Claude targets. Fable 5.2/Opus 5.6 also supply language/explanatory prose; Gemini 4 supplies language/elegance prose only.
- Legacy full/tool-use Gemini records in `v8_2`/`v8_guided` (56 records; not selected) are excluded from behavior and language-only extraction; Gemini 4's language role uses prose-only language records.
- **B24–B40 extension (2026-12-30):** **B24–B25** (root-cause/low-churn editing; hidden bug/task discovery & autonomous extrapolation) and **B26–B40** from the Coder behavior gap audit (cross-layer contract/access-rule; schema/API compatibility; calibrated clarification/authority gate; spec-conflict reconciliation; merge integration; design decision note; direct/proportional communication; Thai/i18n correctness; security/safe-boundary [conditional/evidence-limited]; change-record/docs/PR hygiene; version-control/GitHub workflow (B36); PR review/CI/merge-readiness loop (B37); epistemic calibration/docs-first research (B38); compaction resilience/long-context discipline (B39); safe bounded execution/host protection (B40); v1.1 VCS/GitHub addendum, then v1.2 docs/research addendum, then v1.3 compaction/safety/craft addendum before use) plus extension tags are not part of the original 28 measured invariants above. Definitions, metrics, routing and frozen raw-selection rubric v1.3 (`coder-behavior-rubric-v1.3-2026-12-30`) are in the [2026-12-30 audit report](2026-12-30-coder-behavior-target-audit.md), v5.2 plan §2.1/§2.5/§6.1, and canonical policy.
