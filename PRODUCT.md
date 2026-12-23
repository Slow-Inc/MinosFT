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

MinosFT **succeeds when** the LoRA-adapted model improves **Tool-first rate** and **Recovery rate**, lowers **Hallucinated runtime / loop rate**, maintains high **Tool schema validity**, and passes **Reasoning regression checks** across the target harnesses compared to the unmodified base model.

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
3. **Teacher-grade tool use & readable style (Gemini 4 / Claude)** — use tools directly and efficiently like the teacher models, with clear, well-structured, easy-to-read responses.
4. **Prioritize Recovery trajectories** — upweight examples where `is_error` is read, diagnosed, fixed, and verified.
5. **Start with a LoRA adapter** — iterate fast, stay within local 28GB VRAM / 48GB DDR5 budget, and preserve general reasoning ability.

## Evaluation Metrics
Evaluated before and after LoRA training on the same real-world task suite across Deepseek Harness, OpenCode Browser, and `Strata-xeno`:

- **Tool-first rate:** fraction of tasks requiring file inspection or command execution where the model calls a tool instead of guessing.
- **Hallucinated runtime / loop rate:** frequency of simulated execution output or `<think>` loops without an intervening tool call.
- **Recovery rate:** fraction of `is_error` / error events where the model reads actual output and fixes the issue to pass.
- **Tool schema validity:** rate of tool calls and arguments matching the harness schema.
- **Reasoning regression check:** non-tool reasoning benchmark ensuring no unnecessary tool calls and no degradation of baseline answer quality.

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

MinosFT **ประสบความสำเร็จเมื่อ** โมเดลที่ติด LoRA มี **Tool-first rate** และ **Recovery rate** สูงขึ้น ลด **Hallucinated runtime / loop rate** รักษา **Tool schema validity** ได้สูง และผ่าน **Reasoning regression check** เทียบกับ base model บน target harnesses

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
3. **ใช้ Tool อย่างมีประสิทธิภาพและตอบอ่านง่ายสไตล์ Gemini 4 / Claude** — ใช้เครื่องมือตรงไปตรงมาเหมือน Teacher Model พร้อมการจัดโครงสร้างคำตอบที่ชัดเจน อ่านง่าย
4. **เก็บ Recovery trajectories เป็นหลัก** — ถ่วงน้ำหนักตัวอย่างที่เจอ `is_error` แล้วอ่าน error จริงก่อนแก้จนผ่าน
5. **เริ่มจาก LoRA adapter** — วนรอบทดลองเร็ว คุม VRAM บนเครื่อง 28GB VRAM / 48GB DDR5 และคุมไม่ให้ความสามารถใช้เหตุผลเดิมเสื่อม

## ตัวชี้วัดการประเมินผล (Evaluation Metrics)
เทียบผลก่อนและหลังเทรน LoRA บนชุดโจทย์จริงชุดเดียวกันภายใต้ Deepseek Harness, OpenCode Browser และ `Strata-xeno`:

- **Tool-first rate:** สัดส่วนงานที่ต้องอ่านไฟล์หรือรันคำสั่งแล้วโมเดลเลือกเรียก Tool แทนการเดาคำตอบ
- **Hallucinated runtime / loop rate:** ความถี่ที่โมเดลจำลองผลรันเองหรือคิดวนใน `<think>` โดยไม่มี tool call คั่น
- **Recovery rate:** สัดส่วนครั้งที่เจอ error / `is_error` แล้วอ่านผลลัพธ์จริงกลับมาแก้จนผ่าน
- **Tool schema validity:** อัตราการส่ง tool call และ argument ถูกต้องตาม schema ของ harness
- **Reasoning regression check:** เทียบงานใช้เหตุผลทั่วไปที่ไม่ต้องเรียก Tool เพื่อให้แน่ใจว่าไม่เรียก Tool พร่ำเพรื่อและคุณภาพคำตอบเดิมไม่ตก

## ความปลอดภัยของข้อมูลและข้อควรระวัง
- ห้าม commit โฟลเดอร์ `data/` หรือไฟล์ `.jsonl` ดิบขึ้น Git (อาจมี credentials, โค้ด private และ local paths)
- ก่อนแชร์ dataset หรือ sample ตัวอย่างออกนอกเครื่อง ให้ผ่านขั้น redact และสุ่มตรวจ diff/output อย่างน้อยหนึ่งรอบเสมอ
<!-- lang:end -->
