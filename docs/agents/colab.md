# Colab rules

<!-- lang:en -->
Read this before any Colab call. The rules come from `xenodeve/dynamic-kvcache` (DKV) and `xenodeve/mip-research` (MIP), where each one was written after a real failure. The original text and reasons are in [colab-source-rules.md](colab-source-rules.md).

## Before a VM opens
1. **Do on the PC what the PC can do.** Tests and script checks run locally first.
2. **Try the run on a cheap card first.** The same script and model must pass on a T4 or L4 before an A100 opens. When the model cannot fit those cards (the `Qwen4-35B-A3B` GGUF peaked at 29.3 GB at 16,384 tokens, #12), the first run on the large card is a `--max-steps` probe with a limit in minutes and units, and nothing longer starts before it passes (developer's delegation, 2026-12-26).
3. **Choose the card by calculation:** units = rate × (setup time + work time). Use measured numbers.
4. **Read `colab usage` on every account and tell the developer** the balance and the expected cost.
5. **Set a limit in minutes and in units** for every session.
6. **Put every ready test in one session**, cheapest first. A later stage starts only if the one before passed.
7. **Upload committed code only**, and never a key, token or `.env` file.
8. **Redact and inspect the data before it leaves this PC** (see `CLAUDE.md`, data safety).

## Getting a VM
9. **Select the account with `USERPROFILE`** on every call, and give the driver the full path to `colab.exe`.
10. **For an A100, ask every account that can pay for the session at once.** Keep the first VM, stop the other requests, and stop any second VM. "Service Unavailable" costs nothing.
11. **For 80 GB, use `--gpu A100 --high-mem` and check `nvidia-smi` at once.** Stop a card under 70,000 MiB immediately.

## While it runs
12. **Run stages through a detached runner** with start and end markers, so a lost connection does not lose the job.
13. **A failed status call means "unknown".** It does not mean "running" or "finished".
14. **Copy results to the PC at least every 15 minutes.** A VM can end without warning. For training this includes the checkpoint.
15. **The smoke test must reach the run's peak load:** the longest sequence and the real batch size.
16. **One GPU job at a time on a VM.** The model stays outside the output folder.
17. **Uploads are flat files under `/content`, with LF line endings.** Extend `LD_LIBRARY_PATH`; never replace it.
18. **Pin and record package versions.** Do not build optional kernels from source during setup.

## Ending
19. **Stop the VM as soon as the work ends, fails or reaches its limit.**
20. **Confirm the stop** with `colab sessions` and `colab usage` on every account used: no session of ours, and rate 0 unless other work is running there.
21. **Resume on another account only with the same card, commit and package versions.** Otherwise label it as another environment.

## Measured rates

| Card | Units per hour | Source |
|---|---:|---|
| T4 High-RAM | 2.17 | MinosFT, 2026-12-23 |
| L4 | 2.73 | DKV `colab/README.md` |
| A100 40 GB | about 9.6 | DKV, 2026-12-04 |
| A100 80 GB | 13.1 | DKV `colab/README.md`; an older reading was 8.88 (2026-11-04) |

Rates change. Read the live rate from `colab usage` after a VM opens.

## Not adopted
MIP sends A100 work to the LANTA supercomputer first. That allocation belongs to another project, so MinosFT does not use it. MIP's replay gates and statistics apply to its own experiments.
<!-- lang:end -->

<!-- lang:th -->
อ่านไฟล์นี้ก่อนเรียก Colab ทุกครั้ง กฎมาจาก `xenodeve/dynamic-kvcache` (DKV) และ `xenodeve/mip-research` (MIP) ซึ่งแต่ละข้อเขียนขึ้นหลังเจอปัญหาจริง ข้อความต้นฉบับและเหตุผลอยู่ใน [colab-source-rules.md](colab-source-rules.md)

## ก่อนเปิด VM
1. **อะไรที่ PC ทำได้ให้ทำบน PC** รันเทสต์และตรวจสคริปต์ในเครื่องก่อน
2. **ลองบนการ์ดราคาถูกก่อน** สคริปต์และโมเดลเดียวกันต้องผ่านบน T4 หรือ L4 ก่อนเปิด A100 เมื่อโมเดลใส่การ์ดเหล่านั้นไม่ลง (GGUF ของ `Qwen4-35B-A3B` ใช้สูงสุด 29.3 GB ที่ 16,384 tokens, #12) การรันครั้งแรกบนการ์ดใหญ่ต้องเป็น probe แบบ `--max-steps` ที่มีเพดานเป็นนาทีและหน่วย และห้ามเริ่มงานที่ยาวกว่านั้นก่อนที่ probe จะผ่าน (developer มอบการตัดสินใจ, 2026-12-26)
3. **เลือกการ์ดด้วยการคำนวณ:** หน่วย = อัตรา × (เวลาเตรียม + เวลาทำงาน) โดยใช้ตัวเลขที่วัดจริง
4. **อ่าน `colab usage` ทุกบัญชีแล้วแจ้งนักพัฒนา** ทั้งยอดคงเหลือและค่าใช้จ่ายที่คาด
5. **ตั้งเพดานเป็นนาทีและเป็นหน่วย** ทุก session
6. **รวมทุกการทดสอบที่พร้อมไว้ใน session เดียว** เริ่มจากตัวที่ถูกที่สุด ขั้นถัดไปเริ่มเมื่อขั้นก่อนหน้าผ่านเท่านั้น
7. **อัปโหลดเฉพาะโค้ดที่ commit แล้ว** และห้ามอัปโหลดคีย์ token หรือไฟล์ `.env`
8. **ล้างข้อมูลลับและเปิดตรวจข้อมูลก่อนออกจาก PC เครื่องนี้** (ดู `CLAUDE.md` หัวข้อ data safety)

## การขอ VM
9. **เลือกบัญชีด้วย `USERPROFILE`** ทุกครั้งที่เรียก และส่ง path เต็มของ `colab.exe` ให้ driver
10. **ถ้าใช้ A100 ให้ขอพร้อมกันทุกบัญชีที่ยอดพอจ่ายทั้ง session** เก็บ VM แรกไว้ หยุดคำขอที่เหลือ และปิด VM ตัวที่สองถ้าได้มา คำตอบ "Service Unavailable" ไม่เสียหน่วย
11. **ถ้าต้องการ 80 GB ให้ใช้ `--gpu A100 --high-mem` แล้วเช็ค `nvidia-smi` ทันที** ถ้าการ์ดต่ำกว่า 70,000 MiB ให้ปิดทันที

## ระหว่างรัน
12. **รันแต่ละขั้นผ่านตัวรันที่แยกจากการเชื่อมต่อ** พร้อมเครื่องหมายเริ่มและจบ เพื่อไม่ให้งานหายเมื่อการเชื่อมต่อหลุด
13. **ถ้าเรียกดูสถานะไม่สำเร็จ แปลว่า "ไม่ทราบ"** ไม่ได้แปลว่า "กำลังรัน" หรือ "จบแล้ว"
14. **คัดลอกผลกลับมาที่ PC อย่างน้อยทุก 15 นาที** VM อาจจบโดยไม่เตือน สำหรับการเทรนให้รวม checkpoint ด้วย
15. **การทดสอบ smoke ต้องถึงโหลดสูงสุดของงานจริง:** ความยาวสูงสุดและ batch size จริง
16. **รันงาน GPU ทีละงานบน VM** และเก็บโมเดลไว้นอกโฟลเดอร์ผลลัพธ์
17. **อัปโหลดเป็นไฟล์เดี่ยวใต้ `/content` และใช้ LF ขึ้นบรรทัดใหม่** ให้ต่อเพิ่มใน `LD_LIBRARY_PATH` ห้ามเขียนทับ
18. **ล็อกและบันทึกเวอร์ชันของแพ็กเกจ** ห้าม build kernel เสริมจาก source ระหว่างเตรียมเครื่อง

## ตอนจบ
19. **ปิด VM ทันทีที่งานจบ ล้มเหลว หรือถึงเพดาน**
20. **ยืนยันว่าปิดแล้ว** ด้วย `colab sessions` และ `colab usage` ทุกบัญชีที่ใช้: ไม่มี session ของเรา และอัตราเป็น 0 เว้นแต่มีงานอื่นรันอยู่ที่นั่น
21. **รันต่อบนบัญชีอื่นได้เมื่อการ์ด commit และเวอร์ชันแพ็กเกจเหมือนเดิมเท่านั้น** ถ้าไม่เหมือนให้ระบุว่าเป็นอีกสภาพแวดล้อม

## อัตราที่วัดได้

| การ์ด | หน่วยต่อชั่วโมง | ที่มา |
|---|---:|---|
| T4 High-RAM | 2.17 | MinosFT, 2026-12-23 |
| L4 | 2.73 | DKV `colab/README.md` |
| A100 40 GB | ราว 9.6 | DKV, 2026-12-04 |
| A100 80 GB | 13.1 | DKV `colab/README.md`; ค่าที่อ่านได้ก่อนหน้านั้นคือ 8.88 (2026-11-04) |

อัตราเปลี่ยนได้ ให้อ่านอัตราจริงจาก `colab usage` หลังเปิด VM

## ส่วนที่ไม่ได้นำมาใช้
MIP ส่งงาน A100 ไปที่ซูเปอร์คอมพิวเตอร์ LANTA ก่อน โควตานั้นเป็นของอีกโปรเจกต์ MinosFT จึงไม่ใช้ เกณฑ์ replay และสถิติของ MIP ใช้กับการทดลองของ MIP เอง
<!-- lang:end -->
