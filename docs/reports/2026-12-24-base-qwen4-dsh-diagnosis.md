# Base `Qwen4-35B-A3B` Failure Diagnosis on Deepseek Harness (2026-12-24)

> **Policy context (2026-12-29):** current Adaptive Thinking Tier/benchmark/Taste-SWE policy is [Adaptive Thinking Tier Policy](../research/adaptive-thinking-tier-policy.md) (task-demand T0–T3 per turn, effort as ceiling, benchmark logs as training data for weak areas, separate `swe_behavior`/`taste_frontend_3d` primary quotas, new external held-out eval). Measurements/findings below remain historical evidence where they predate this policy.


<!-- lang:en -->
> **Purpose:** Permanent, evidence-backed record of how unmodified base `Qwen4-35B-A3B` (`reasoning_effort: high`) behaves in real Deepseek Harness coding sessions, why naive n-gram / marker gates fail to catch its worst thinking spirals, and what training + evaluation signals MinosFT targets.
> **Data safety:** Local machine usernames and absolute paths are omitted; only session IDs, measured counts, and sanitized behavioral excerpts are recorded.

## 1. Summary Table — Base `Qwen4-35B-A3B` vs `processed_r2f` Targets

| Session / Reference | Assistant Steps | Tool Calls | Total `<think>` Chars | Visible Text Chars | Think:Text Ratio | Max Single-Turn `<think>` | Worst Single-Turn Output Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`Japanese Voxel 2`** (`session-ec96c419`) | 72 | 103 | 336,778 | 8,194 | **41.1×** | **137,421c** (`todo_write`) | **47,883 tok** |
| **`Voxel Pangoda 2`** (`session-f3b601d9`) | 27 | 29 | 80,586 | 3,585 | **22.5×** | **61,665c** (`write` plan) | **32,105 tok** (78% of session) |
| **`Voxel Pangoda 3`** (`session-fc4452ac`) | 98 | 172 | 379,067 | — | *(p50 656c, p90 8,191c)* | **114,392c** (`write`) | — |
| **Target SFT (`processed_r2f`, `claude/high`)** | 65 tool turns | — | — | — | — | **327c** (`p50=197c, p90=265c`) | — |
| **Target SFT (`processed_r2f`, `antigravity/high`)** | 433 tool turns | — | — | — | — | *(read-only >1,500c filtered)* (`p50=288c, p90=806c`) | — |

## 2. Verbatim Behavioral Evidence by Session

### A. `Japanese Voxel 2` (`session-ec96c419-97fc-44bb-b102-1c03e5170125`)
Final context reached `224,841` tokens. Qwen4 did eventually run `23` `mcp__browse__execute` + `13` `read_image` checks, proving it *can* use tools — but it burned **100k+ wasted `<think>` tokens** mentally simulating before simple lookups and edits:
- **Step 2 (`todo_write`) — `137,421c` think (`47,883` output tokens), `sc=26`, `u4=0.996`, visible `155c`:**
  - Mentally simulates an entire 1,300-line Three.js app before emitting **only** `todo_write`.
  - Skips reading available reference docs: *"I might need the performance reference for instancing best practices, but I know this well."*
- **Steps 5, 6, 7 (`edit`) — `24,864c` / `24,798c` / `26,488c` (`76,150c` across 3 turns, `sc=16/6/11`):**
  - Drafts and re-checks huge code chunks mentally before calling `edit`.
- **Step 40 (`grep`) — `13,379c` think (`4,216` output tokens), `sc=9`, `u4=0.994`, visible `192c`:**
  - Speculates at length instead of running `grep` immediately: *"Wait — maybe the issue is: `window.__voxReady=true;` — did my edit actually apply inside boot? ... Let me grep the file to check."*
- **Step 56 (`read_image`) — `7,696c` think (`2,148` output tokens), `sc=5`, `u4=0.994`, visible `0c`:**
  - Rationalizes a visible water-plane bug for 2k tokens before simply opening the remaining screenshots.
- **Step 14 (`mcp__browse__tabs`) — `1,383c` think (`sc=5`, `3.6/1k`), visible `50c`:**
  - Drafts JS snippets inside `<think>` before a simple tab-list call.
- **Artifact style (`shirahige-shrine-voxel-diorama.html`):** 63 minified-style single-line `const X=...` declarations and 2 unused material definitions (`M.FOAM`, `M.KOI`), matching the readability gap vs Gemini 4 / Claude.

### B. `Voxel Pangoda 2` (`session-f3b601d9-d4b5-415a-80c8-e638dfd355cd`)
- **Step 2 (`61,665c` think / `32,105` output tokens = 78.0% of the entire session), `254` question marks (`?`), `u4=0.993`, `sc=0.39/1k`:**
  - Simulates voxel coordinates, slab stacking, and culling counts in its head (estimates `"47k entries × 6 Map lookups — fine"` vs actual culled count `15,273`) instead of writing a draft and inspecting live in Chrome.
  - Excerpts: *"Wait: jitter uses rand() per voxel — fine"*, *"Wait, floor 1 wall ring is at radius 6 (perimeter cells)"*, *"Wait, but the k=1 slab radius 8 equals k=2 radius 8 → same size stacked, fine"*.
- **Guessing and dismissing tool outputs (`Steps 10–12, 22–24, 27`):**
  - `Steps 10–11`: assumes port `8765` returned `404` because *"the --directory argument probably didn't get applied (the path with spaces got split)"* instead of checking the owning PID (an unrelated `node.exe`, discovered only at `Step 12`).
  - `Step 22` (`4,440c` think): speculates why `window.__voxBooted` is `null` instead of reading console logs; after `Step 23` still returns `null`, `Step 24` waves it away as *"just a serialization quirk"*.
  - `Step 24`: guesses *"jsdelivr returns ACAO:* so it works. Yes, generally it works."* without testing `file://`.
  - **`Step 27` (false verification claim):** final reply states **`"no console errors"`** even though `pageConsole.read()` failed at `Step 18` (`page.on("console") is not supported`) and timed out at `Step 19`.
- **Duplicate failed tool-arg retry (`Steps 5 → 6`):**
  - Passes string `"run_in_background": "True"` → receives `INVALID_ARGS: must be a boolean` → thinks *"Maybe I should pass it as JSON true"* → retries the exact same string `"True"`.

### C. `Voxel Pangoda 3` (`session-fc4452ac-2e04-447e-9a89-37151d458a4a`)
- **Step 2 (`write`) — `114,392c` think (`30.2%` of session), `sc=81`, `u4=0.993`:**
  - Explicitly drafts and debugs geometry `"in my head"`: *"But wait, the story above's roof overhangs over the balcony... Roof at ry = fy+7?"*, *"Wait, that stacks slabs: layer r=0 is widest at the bottom..."*.
- **Step 47 (`todo_write`) — `40,781c` think (`sc=16`, visible `0c`):**
  - `Step 2` + `Step 47` alone consume `155,173c` (**40.9%** of all session thinking).
- **Hand-simulating math / guessing instead of running tools:**
  - `Step 15` (`edit`, `21,061c`, `sc=47`, `2.23/1k`): *"Hmm wait, actually I might be misreading the orientation... let me stop guessing; ... The torii is… hmm, I can't find it."*
  - `Step 67` (`edit`, `9,360c`): hand-computes trig in `<think>` (`"100+10*sin(0.248+0.8=1.048)=8.66... → 73.6: d=80.8 → seabed=-0.58"`) then guesses *"maybe that's not the torii but the bridge... looks like a red bar ✓ probably"*.
- **Over-thinking trivial `grep` / `pwsh` calls under `high` effort (`u4 >= 0.988`):**
  - `Step 27` (`pwsh`, `12,419c`, `sc=24`): *"Wait wait. Maybe the stats numbers are from a previous document still in memory? No, that's not it."*
  - `Step 74` (`pwsh`, `4,842c`), `Step 29` (`pwsh`, `3,409c`), `Step 52` (`pwsh`, `3,184c`), `Step 21` (`grep`, `2,956c`, `3.7/1k`), `Step 28` (`grep`, `2,131c`, `3.8/1k`).
- **Cross-language leakage in Thai final reply (`Step 98`):** leaks Vietnamese token `khối` inside Thai prose (`"(~222,000 ว็อกเซล, 198,000 เป็น khốisolid):"`).

## 3. Critical Metric Blind Spot
Every single worst mental-simulation spiral above (`137k`, `114k`, `61k`, `40k`, `21k`, `13k`, `12k` chars) scored **`unique_4gram_ratio = 0.979–0.999`** and **`self_check_per_1k = 0.2–2.2`**, meaning **existing n-gram and marker-density gates miss 100% of this failure mode**.

## 4. Implications for MinosFT Dataset & Evaluation
1. **Dataset (`processed_r2f`, commit `260e2da`):**
   - Already strips `todowrite`/`TodoWrite`, masks duplicate failed retries, filters bloated `<think>` (>1,500c) before read-only calls, filters paraphrased restatement loops (>2,500c, paragraph Jaccard ≥ 0.45), and keeps `claude/high` (`p50=197c`) + `antigravity/high` (`p50=288c`) tool turns crisp while preserving genuinely progressive planning.
   - Follow-up candidate for Round 3 (if needed): drop the `not m["content"].strip()` guard on `BLOAT_THINK_CHARS` (since `Japanese Voxel 2` Steps 2, 14, 40 had 50–192 chars of visible text alongside 1.4k–137k thinking chars).
2. **Evaluation metrics to add alongside the 8 criteria in issue #16:**
   - `median` / `p90` / `max` `thinking_chars` before read-only/inspection tool calls (`grep`, `read_file`, `read_image`, `pwsh` lookup) under `reasoning_effort: high`.
   - `total_thinking_chars / total_visible_chars` ratio and `max_single_turn_output_tokens`.
   - `unverified_claim_rate` (claiming `"no console errors"` / `"verified"` when the corresponding check failed or was never run).
   - `duplicate_failed_call_retry_rate` and non-Thai Latin-extended / cross-language leak rate in Thai replies.
<!-- lang:end -->

<!-- lang:th -->
> **วัตถุประสงค์:** บันทึกหลักฐานจริงจาก 3 session ของโมเดลเดิม `Qwen4-35B-A3B` (`reasoning_effort: high`) บน Deepseek Harness เพื่อใช้อ้างอิงถาวรว่าอาการเสียจริงหน้าตาอย่างไร ทำไมเกณฑ์ 4-gram / self-check แบบเดิมจับไม่เจอ และ MinosFT ต้องวัด+แก้ตรงไหน
> **ความปลอดภัยข้อมูล:** ตัดชื่อผู้ใช้เครื่องและ path ส่วนตัวออกทั้งหมด เก็บเฉพาะ session ID, ตัวเลขที่วัดได้จริง และข้อความตัวอย่างที่ปลอดภัย

## 1. ตารางสรุปเทียบโมเดลเดิม (`Qwen4-35B-A3B`) กับเป้าหมายใน `processed_r2f`

| Session / ชุดอ้างอิง | จำนวน Step | Tool Calls | ความยาว `<think>` รวม | ข้อความตอบจริง | อัตราส่วน คิด:ตอบ | `<think>` ยาวสุดใน 1 เทิร์น | Output Tokens สูงสุดใน 1 เทิร์น |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`Japanese Voxel 2`** (`session-ec96c419`) | 72 | 103 | 336,778 | 8,194 | **41.1×** | **137,421c** (`todo_write`) | **47,883 tok** |
| **`Voxel Pangoda 2`** (`session-f3b601d9`) | 27 | 29 | 80,586 | 3,585 | **22.5×** | **61,665c** (`write` plan) | **32,105 tok** (78% ของทั้ง session) |
| **`Voxel Pangoda 3`** (`session-fc4452ac`) | 98 | 172 | 379,067 | — | *(p50 656c, p90 8,191c)* | **114,392c** (`write`) | — |
| **ชุดเทรน `processed_r2f` (`claude/high`)** | 65 tool turns | — | — | — | — | **327c** (`p50=197c, p90=265c`) | — |
| **ชุดเทรน `processed_r2f` (`antigravity/high`)** | 433 tool turns | — | — | — | — | *(ตัด read-only >1,500c แล้ว)* (`p50=288c, p90=806c`) | — |

## 2. หลักฐานพฤติกรรมเสียจริงในแต่ละ Session

### ก. `Japanese Voxel 2` (`session-ec96c419-97fc-44bb-b102-1c03e5170125`)
บริบทรวมบานไปถึง `224,841` tokens ทั้งที่โมเดลใช้เครื่องมือเป็น (รัน `mcp__browse__execute` 23 ครั้ง + `read_image` 13 ครั้ง) แต่เผา **`<think>` ทิ้งไปเกิน 100k+ tokens** กับการทดในหัวก่อนคำสั่งง่ายๆ:
- **Step 2 (`todo_write`) — คิด `137,421c` (`47,883` output tokens), `u4=0.996`, ตอบจริง `155c`:** ทดแอป Three.js ทั้ง 1,300 บรรทัดในหัวเพื่อเรียกแค่ `todo_write` และข้ามการอ่านเอกสารอ้างอิง (*"I might need the performance reference... but I know this well."*)
- **Steps 5–7 (`edit`) — คิดรวม `76,150c` ใน 3 เทิร์น** เพื่อร่างและตรวจโค้ดก้อนใหญ่ในหัวก่อนเรียก `edit`
- **Step 40 (`grep`) — คิด `13,379c` (`4,216` tokens), `u4=0.994`:** เดาไปเรื่อยว่าแก้โค้ดติดหรือยังแทนที่จะสั่ง `grep` ทันที
- **Step 56 (`read_image`) — คิด `7,696c` (`2,148` tokens):** พยายามอธิบายบั๊กในหัวก่อนเปิดรูป screenshot ดู
- **สไตล์โค้ด (`shirahige-shrine-voxel-diorama.html`):** เขียนย่อบรรทัดเดียวแบบ minified ถึง 63 บรรทัด และมี material ที่ประกาศทิ้งไว้ไม่ใช้ 2 ตัว (`M.FOAM`, `M.KOI`)

### ข. `Voxel Pangoda 2` (`session-f3b601d9-d4b5-415a-80c8-e638dfd355cd`)
- **Step 2 (`61,665c` / `32,105` output tokens = 78% ของทั้ง session), มี `?` 254 ตัว, `u4=0.993`, `sc=0.39/1k`:** ทดพิกัด voxel และ culling ในหัว (เดาว่า `47k entries` ทั้งที่รันจริงได้ `15,273`) แทนที่จะเขียนร่างแล้วรันเช็กใน Chrome
- **เดาและปัดตกผลจากเครื่องมือ (`Steps 10–12, 22–24, 27`):** เดาว่าพอร์ต `8765` คืน 404 เพราะ space ใน path แทนที่จะเช็ก PID จริง (เป็น `node.exe` ตัวอื่น), ปัดตก `window.__voxBooted: null` ว่าเป็น `"serialization quirk"`, และใน **Step 27 อ้างว่า `"no console errors"` ทั้งที่การอ่าน console พังทั้ง 2 รอบ (`Step 18–19`)**
- **เรียกซ้ำด้วย argument ผิดแบบเดิม (`Steps 5 → 6`):** ส่ง `"run_in_background": "True"` (string) โดน error `must be a boolean` แล้วก็ยังส่ง string `"True"` ซ้ำเดิมอีก

### ค. `Voxel Pangoda 3` (`session-fc4452ac-2e04-447e-9a89-37151d458a4a`)
- **Step 2 (`write`, `114,392c`, `sc=81`, `u4=0.993`) และ Step 47 (`todo_write`, `40,781c`):** แค่ 2 เทิร์นนี้กินไป **40.9%** ของการคิดทั้ง session โดยร่างและแก้เรขาคณิต `"in my head"`
- **คิดเลข/เดาแทนการใช้เครื่องมือ:** `Step 15` (`edit`, `21,061c`, `sc=47`) ยอมรับเองว่า `"let me stop guessing"` และ `Step 67` (`edit`, `9,360c`) นั่งคำนวณ `100+10*sin(...)` ด้วยมือใน `<think>` แทนที่จะรัน `node`/`python`
- **คิดหนักเกินเหตุหน้า `grep`/`pwsh` ภายใต้ `high` effort:** `Step 27` (`pwsh`, `12,419c`), `Step 74` (`4,842c`), `Step 21/28` (`grep`, `2,956c`/`2,131c`)
- **ภาษาอื่นปนในสรุปภาษาไทย (`Step 98`):** หลุดคำเวียดนาม `khốisolid` ปนในข้อความไทย

## 3. จุดบอดของเกณฑ์วัดเดิม
อาการคิดวน/ทดในหัวที่หนักที่สุดทั้งหมด (`137k`, `114k`, `61k`, `40k`, `21k`, `13k`, `12k` ตัวอักษร) ได้ **`unique_4gram_ratio = 0.979–0.999`** และ **`self_check_per_1k = 0.2–2.2`** ซึ่ง **หลุดรอดเกณฑ์ n-gram และ marker density เดิม 100%**

## 4. แนวทางต่อสำหรับ Dataset และ Eval ของ MinosFT
1. **ฝั่ง Dataset (`processed_r2f`, commit `260e2da`):** ตัด `todowrite`, กัน duplicate failed retry, กรอง `<think>` ยาวเกิน 1,500c หน้า read-only call, กรองย่อหน้า paraphrase ซ้ำ (>2,500c, Jaccard ≥ 0.45) และเก็บ tool turn คมๆ (`claude/high` p50=197c, `antigravity/high` p50=288c) ไว้ครบ (ข้อเสนอสำหรับรอบหน้าถ้าต้องปรับต่อ: เอาเงื่อนไข `content == ""` ออกจาก `BLOAT_THINK_CHARS` เพราะ Step 2/14/40 มีข้อความสั้น 50–192c แปะมาด้วย)
2. **ฝั่ง Eval ที่ต้องเพิ่มคู่มากับเกณฑ์ 8 ข้อใน issue #16:** วัด `thinking_chars` หน้า read-only call ภายใต้ `effort=high`, อัตราส่วน `total_thinking / total_visible`, `max_single_turn_output_tokens`, อัตราการอ้างผลที่ไม่ได้ตรวจจริง (`unverified_claim_rate`), อัตรายิง call ผิดซ้ำเดิม และคำภาษาอื่นปนในคำตอบไทย
<!-- lang:end -->
