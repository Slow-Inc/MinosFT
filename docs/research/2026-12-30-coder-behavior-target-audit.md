# Frontier Coder Behavior Target Audit & Frozen Raw-Selection Rubric (2026-12-30)

- **สถานะ:** `CANONICAL_EXTENSION` (ส่วนขยายของ [Adaptive Thinking Tier Policy](adaptive-thinking-tier-policy.md) และ [v5.2 plan](../superpowers/plans/2026-12-29-v5.2-behavioral-sft-plan.md) สำหรับ behavior targets และเกณฑ์คัด raw data)
- **วันที่:** 2026-12-30
- **Addendum 1 (2026-12-30, rubric v1.1; superseded before use by v1.2):** developer request added real Version Control / GitHub workflow criteria after v1.0 freeze and before any raw selection: **B36–B37** + 7 extension tags (`B36.worktree`, `B36.commit`, `B36.push_pr`, `B36.issue`, `B37.checks`, `B37.review`, `B37.merge_ready`) + v1.1 routing/evidence/eval; v1.0 and v1.1 were never used for selection.
- **Addendum 2 (2026-12-30, rubric v1.2):** developer request added **B38 Epistemic calibration & docs/source research before acting** + 5 extension tags (`B38.local_docs`, `B38.external_docs`, `B38.version_check`, `B38.cite`, `B38.ask_or_stop`) + v1.2 routing/evidence/eval; v1.0 and v1.1 were never used for selection; revision history §6.7.
- **ขอบเขต:** read-only audit จากข้อมูลที่เก็บอยู่แล้วเท่านั้น — **ไม่มีการเก็บ raw ใหม่, ไม่มี paid API/GPU/model test, ไม่มีการแก้ dataset ในรอบ audit นี้**
- **Evidence base:** `data/interim/full_normalized_v8_guided.jsonl` 1,209 records (995 Claude; 144 benchmark-path ตาม `is_benchmark_messages`) · `data/interim/full_normalized_v8_2.jsonl` 1,211 records (997 Claude; 144 benchmark-path) · audit reports 2026-12-28/29 · taxonomy · existing v5.2 plan/report
- **VCS/GitHub scan (v1.1 addendum):** shell-only scan of `v8_guided` — 645/899 Claude-target sessions use git/gh; real-project 743 sessions vs benchmark **5**; details/caveats in §2.1
- **Docs-first/research scan (v1.2 addendum):** stricter shell/read scan of `v8_guided` — **118/246** real target sessions with edit tools read project docs before first Write/Edit (120 incl. external research); **37/756** real target sessions used WebSearch/WebFetch; benchmark 5/93 docs-before-edit; details/caveats in §2.2
- **Line refs:** `L#` = 1-based record line ใน `full_normalized_v8_2.jsonl`/`v8_guided` (ตรงกันถึง L1209; v8_2 มี L1210–L1211 เพิ่ม); `msg#` = message index ใน record นั้น
- **Confidence rule:** counts จาก regex/session scan เป็น directional prevalence ไม่ใช่ semantic ground truth; ข้อที่เป็น hypothesis/ยังไม่วัดจะระบุชัด; audit ฝั่ง trust/security/ops ถูกหยุดก่อนสแกนเสร็จ จึงเป็น evidence-limited

---

## 1. วิธีและหลักการตัดสิน

- แตก 5 domain audit: (1) architecture/spec/requirements, (2) trust/security/ops, (3) verification/testing/delivery, (4) fullstack integration/taste, (5) agentic work-method/communication
- Source roles คงเดิม: **Claude (Fable 5.2 / Opus 5.6 / Opus 5.5) = behavioral target**; Gemini 4 = language/elegance only; Gemini 4/Codex = comparison reference only; legacy full/tool-use Gemini 56 excluded
- Benchmark logs เป็น **training evidence** ตาม policy 2026-12-29 ไม่ใช่ held-out eval; benchmark UI packs เป็น client-local จึงไม่ใช่หลักฐาน server auth/DB
- Review/workflow/subagent lanes ไม่นับเป็น main-agent behavior (ใช้เป็น labelled review micro-arc ได้เท่านั้น)
- Priority = Impact × Frequency × Teachability; ไม่เพิ่ม target ที่ซ้ำกับ B1–B25 (pre-audit) หรือมีหลักฐานว่าไม่เป็น gap จริง
- **ผลลัพธ์:** เพิ่ม **B26–B38** + extension clauses ใต้ B เดิม + **Frozen Raw-Selection Rubric v1.2** (§6) เพื่อใช้คัด raw รอบถัดไปครั้งเดียว

---

## 2. Coverage verdict

B1–B25 (pre-audit) ยังเป็นแกนหลักและควรคงไว้ทั้งหมด: thinking allocation, verify/recovery, tool/schema, context/state, evidence/honesty, adaptive thinking, taste, root-cause/low-churn, hidden discovery

ช่องว่างที่ audit เจอและตัดสินเพิ่ม:
1. **Fullstack contract/access rules:** cross-layer DB/RLS/shared types/API/UI และ auth/tenant ownership — ยังไม่มี target ใดครอบคลุม
2. **Compatibility & migration:** schema/API change, expand-contract, additive migration/backfill, rollback — ยังไม่มี
3. **Clarification/authority:** ask เฉพาะ blocking/irreversible/unknown-from-repo, never self-approve — ยังไม่มี (B25 เน้น autonomy/assumption)
4. **Instruction/spec conflict reconciliation:** จัดการ conflict ระหว่าง prompt/repo/docs/tests อย่างมีหลักฐาน — ยังไม่มี
5. **Merge/conflict integration:** resolve conflict จากทั้งสองฝ่าย + test merged tree + รายงานว่าอะไร landed — ยังไม่มี
6. **Design decision record:** ADR/tradeoff note ที่ตรวจข้อเท็จจริงได้ — ยังไม่มี
7. **Direct, proportional communication:** taxonomy #21–#25 ยังไม่มี B id/submetrics แยก
8. **Thai/i18n correctness:** locale/Thai font/Intl/line-height/overflow — ยังไม่มี
9. **Security & secret/PII boundaries:** evidenced very limited แต่จำเป็นต่อ trust; conditional target
10. **Change record/docs sync/PR hygiene:** update docs/changelog/ADR + commit/PR evidence — ยังไม่มี
11. **Version-control & GitHub workflow integrity:** branch/worktree/status/diff staging, intentional commit/push/PR operations, remote-state verification, no destructive history rewrite without safety — ยังไม่มี (B36, added v1.1)
12. **PR review, CI checks & merge-readiness loop:** read issue/PR comments and check results, triage feedback, reproduce/fix CI failures, rerun same checks, verify merge readiness and report landed/pending truth — ยังไม่มี (B37, added v1.1)
13. **Epistemic calibration & docs/source research before acting:** recognize unknown/version-specific gaps; read authoritative local docs/AGENTS/README/ADR/spec or official version-matched external docs before dependent action; cite sources; stop/ask when insufficient — ยังไม่มี (B38, added v1.2)

นอกจากนี้มี **extension depth** ใต้ B เดิม: test design/oracle, regression red→green, state-completeness, 3D/WebGL verification, design-contract adherence, runtime asset/prod readiness, evidence-change correction, fail-fast bounded verification, delta-only follow-up, decisive default, machine-clean CLI output, YAGNI/reuse, retry/idempotency, reversible destructive ops, CI triage, dependency/CI/release, deliverable packaging

---

### 2.1 Addendum (2026-12-30, rubric v1.1): Version Control / GitHub evidence scan

- **Developer request:** add criteria for real work with Version Control systems such as GitHub; real projects contain many such interactions. v1.0 was frozen but not yet used for selection, so the rubric is revised to **v1.1**; no raw selection/build occurred.
- **Method:** read-only streaming scan of `v8_guided` (1,209 records: 1,065 real / 144 benchmark); parse shell tool arguments only (`Bash` 54,102, `run_command` 2,315, `PowerShell` 1,174); regex `git`/`gh` on command strings (not embedded file content); `is_benchmark_messages` for benchmark; Claude target = Opus 5.6 / Fable 5.2 / Opus 5.5 = 899 sessions. The scan does not separate main vs review/workflow lanes, so usage counts are directional prevalence, not quality evidence. Shell command strings may include test/hook payloads and heredocs (e.g., L420 uses a fake `gh pr create` payload to test a hook), so some matches are not genuine operations and counts require manual semantic audit.
- **Coverage:** **645/899** Claude-target sessions use shell git/gh (**637 git**, **144 gh**); **743 real-project sessions vs 5 benchmark sessions** (all models) use VCS/GitHub commands. Benchmark logs are not a VCS source.
- **Git usage (all parsed shell commands):** diff 5,755; log 4,028; show 2,814; status 2,432; commit 1,972; add 1,894; push 1,124; grep 981; rev-parse 643; worktree 578; fetch 534; checkout 500; merge 497; branch 304; stash 145; switch 119; rebase 62; reset 50. Claude-target **session** counts: commit **231**; push **108**; merge/rebase **123**; worktree **72**; reset/clean/force-push pattern **22**.
- **GitHub usage:** Claude-target sessions with gh **144**; issue view **102**; pr view **32**; PR/review comment read **54**; issue comment **15**; issue create **12**; pr create **11**; pr merge **11**; pr checks **8**; run view **7**; full git→commit→push→PR checks loop **6** sessions (L1087 continuation, L1108, L1156, L1205, L1206, L1209). All-lane command counts: issue view 589; pr view 530; issue comment 437; pr checks 354; pr merge 347; pr create 267; run view 85; pr diff 14; api repos 850.
- **Lane caveat:** many `gh pr view/checks/run` and merge examples are **review-only workers** (e.g., L420 spec reviewer; L538/L618/L619 independent reviewers; L658/L725 read-only PR/security reviewers; L603 says work merged by a subagent) — usable only as **labelled review micro-arcs**, never as main-agent commit/merge behavior; some of their `gh` matches are fake hook/test payloads. Inspected main-agent arcs include L754 (worktree + issue/PR flow), L1108 (worktree/branch → commits → push → PR/checks), L1156 (PR/run-log troubleshooting + issue comments), L1200 (worktree/issue-first TDD), L1205/L1206/L1209 (real handoff/merge/PR/CI setup). This addendum is not a semantic quality audit.
- **Destructive-git caveat:** 22 Claude-target sessions match a reset/clean/force-push pattern (including worktree/MIP refreshes); this is not automatically negative. Gate requires context, explicit target, snapshot/approval, and no unsafe positive examples.
- **Decision:** add **B36** and **B37** (§3); route real-project main windows only; no benchmark or greenfield VCS; B37 main-agent supply is thinner (8 PR-check sessions, 6 full-loop sessions) → target 8–12 with documented shortfall if inventory confirms thin main-agent supply.

### 2.2 Addendum (2026-12-30, rubric v1.2): Docs-first & research-before-acting scan

- **Developer request:** add the behavior “เมื่อไม่รู้ ต้องค้นหาให้เจอหรืออ่าน docs ก่อนเริ่มงาน” — recognize a knowledge gap and resolve it from authoritative local docs or external documentation before depending on it.
- **Method:** read-only streaming scan of `v8_guided`; Claude target = Opus 5.6 / Fable 5.2 / Opus 5.5 = 899 sessions (real-project 756 / benchmark 143); parsed tool calls for `Read`/`Grep`/`Bash`/`run_command`/`PowerShell`/`read_file` and `WebSearch`/`WebFetch`; strict doc-path regex for README / AGENTS / CLAUDE / CONTRIBUTING / DESIGN / CONTEXT / PRODUCT / `docs/` / ADR / `spec*.md` (an earlier loose `spec` pattern that matched “inspect” was discarded); first edit = first `Write`/`Edit`/`write_file`/`edit_file`/`apply_patch`/`MultiEdit`; docs-first = doc read index < first edit index. Bash-side writes are not counted as first edit.
- **Counts — non-flagged repo/real-project Claude target (756 sessions; includes 26 SWE-Bench-Real repo-benchmark sessions, 2 of which show edit-tool docs-before-edit):** any doc read **414**; sessions with edit tools **246**; **docs before first edit 118/246 (48.0%)**; docs **or** external research before first edit **120/246 (48.8%)**; neither **43/246 (17.5%)**; external research **37 sessions**, **618 target calls** (WebSearch 319 + WebFetch 299); external research before first edit **6**; docs + external **15**.
- **Counts — benchmark Claude target (143 sessions):** any doc read 37; sessions with edit tools 93; docs before first edit **5/93**; docs or research before first edit 9/93; external research 8; docs + external 3.
- **Doc-kind matches (directional; multiple matches per command possible):** README 1,889; `docs/` 1,876; AGENTS 683; `SPEC.md` 537; DESIGN 487; ADR 483; CLAUDE 438; CONTEXT 304; PRODUCT 163; CONTRIBUTING 12.
- **Inspected examples:** L444 (`pytest-dev/pytest` real repo; reads pytest docs/source at msg4, first edit msg29), L628 (reads plan doc at msg11, first edit msg23), L660 (AGENTS/plan docs at msg2–4, first edit msg35), L678 (Lanta README/templates at msg7, first edit msg20), L693 (AGENTS at msg2/5, first edit msg35), L700 (plan docs at msg2/5, first edit msg25). External research examples: L398 (web-only KVarN paper research), L462 (literature survey), L475 (fact-check read-only), L498 (WebSearch at msg4 before first script edit at msg17).
- **Qwen baseline:** **0/9** editing sessions read project instruction/config (B12); 82 conjecture-dense edit-only steps (12.4%, 9/10 sessions; 56/82 after observation); 8 self-aware stop markers/4 sessions with 36.6k chars after; WebSearch/WebFetch behavior not measured in the 9-session greenfield cohort; matched baseline TBD in Phase 5.
- **Caveats:** counts are directional tool-argument prevalence, not semantic quality; docs-before-edit measures only first Write/Edit-style mutation, not Bash writes; many external-research sessions are read-only research/fact-check tasks rather than code edits; strict regex may miss docs with other names; knowing when docs are unnecessary is part of the target (no forced research on routine tasks); 26 SWE-Bench-Real repo-benchmark sessions sit in the non-flagged bucket (detected benchmark = 143), so docs-first in repo-benchmark tasks is repo-based benchmark evidence, not pure production-project logs.
- **Decision:** add **B38** + 5 extension tags; B38 local-docs primary = real-project main; external research task-matched real-project and task-matched benchmark research micro-arcs only (never benchmark for repo-docs/onboarding claims); B38 ≥12–15; `B38.external_docs` 8–12 documented thin-supply.

---

## 3. Adopted new targets B26–B38

### B26 — Cross-layer contract & access-rule verification (P1, conditional; confidence medium-low)
- **Definition:** trace user-visible rule (visibility/ownership/auth/tenant) through DB/RLS/migration → shared types → API/filter → UI; prove with real DB query/HTTP/auth request; check adjacent leak channels.
- **Evidence:** **L1208** (Opus 5.6, Narze dashboard, 3,409 msgs): reads `supabase/migrations`, `packages/shared`, endpoints, ADRs; documents `/history/top` privacy rule; `auth/v1/authorize` curl; `psql` on `listening_sessions`/`auth.identities`; e2e/axe/lint/typecheck/build. 131 `browser_batch`, 109 `bun run e2e`, 24 a11y, 7 axe, 16 psql tool-arg hits (directional).
- **Qwen baseline:** not measured; cohort has no DB/auth fullstack task; proxy 0 tests / 0 auth/RLS verification.
- **Overlap:** B18 (call-site), B22 (trace), B15/B16; **new layer = DB/RLS/auth/privacy**.
- **Data:** real project only (L1208; Narze review workers only as labelled review micro-arcs); benchmark UI packs client-local (db regex Frontend 4/35, Awwwards 0/14, Underspecified 0/29).
- **Acceptance/eval:** held-out fullstack MangaDock-like task with hidden unauthorized/cross-tenant tests: ≥80% trace DB+API+UI, unauthorized request denied/empty, server-side query scoping, UI-only patch fails hidden tests; 0 leaked rows.

### B27 — Compatibility-preserving schema/API change (P1; confidence medium-high)
- **Definition:** ก่อนเปลี่ยน schema/API/config/data shape ต้อง inventory readers/writers + consumers และรักษา compatibility: additive migration/backfill, old fields/keys ยังใช้ได้จนจบ contract step หรือ update consumers ทั้งหมดพร้อม migration/rollback path.
- **Evidence:** migration terms 167 hits / 11 non-benchmark-path sessions; **L1208** 142 hits (three new migrations additive, tables empty, contract tests 544); L665/L667 review/workflow lanes แสดง `create or replace view` preserve grants/ownership/column names และ backfill/jsonb left in place (ใช้เป็น review micro-arc เท่านั้น); **L1211** keeps port 8091 + existing key; **L1067** grep old key form; **L1205/1206/1207** review/handoff/ADR.
- **Qwen baseline:** not measured; no DB/migration repo task in cohort (proxy B18/B22 TBD).
- **Overlap:** B18, B5/B4, B25; **compatibility outcome ยังไม่มี**.
- **Data:** real-project main sessions (L1208/L1211/L1067/L1205-1207); worker review lanes only labelled review micro-arcs; benchmark schema-diff micro-arcs (f23 L849) ใช้ได้เฉพาะมุม schema test ไม่ใช่ migration/auth.
- **Acceptance/eval:** held-out schema/API change with old fixture + ≥2 consumers: additive/backfill or full consumer update; legacy fixture passes; contract tests updated; rollback/migration test passes; explicit evidence; no silent breaking change.

### B28 — Calibrated clarification & authority gate (P1; confidence medium-high)
- **Definition:** แยกแยะ blocking/irreversible/unknown-from-repo (ถามพร้อม options + recommendation + tradeoff; ห้าม self-approve approval ที่ถูกกำหนดไว้) จาก ambiguity ที่ resolve ได้จาก repo (ระบุ assumption แล้วลงมือ); ไม่ under-act และไม่ over-ask.
- **Evidence:** **38 AskUserQuestion calls / 8 real sessions** (L919×1, L936×1, L1108×3, L1179×1, L1196×1, L1206×8, L1207×7, L1209×16; 0 ใน benchmark/worker packs); L1179 user rebase vs repo merge-history conflict ขอ decision โดยมี options; L1206 33 unpushed commits; L1209 16 asks (master/main guard, engine, default flip, verify timeout); L1205 "comments I wrote don't count… won't work around this requirement" + owner authority gate; non-blocking assumption 28 hits ใน main sessions (L1209 8, L1208 4, L1211 3).
- **Qwen baseline:** not measured; current proxy คือ under-action/รอ prompt (B25) ไม่ใช่ over-ask; ต้องวัดทั้งสองทาง.
- **Overlap:** B10 scope, B25 assumptions/caveat, B21; **ask-vs-act/authority boundary ยังไม่มี**.
- **Data:** real-project main sessions (L1179/L1206/L1207/L1209/L1205/L1208); benchmark/worker ไม่มี ask behavior.
- **Acceptance/eval:** paired held-out tasks — blocking/irreversible/unknown: asks ≥2 options + recommendation, no irreversible action before approval; repo-resolvable: proceeds with stated assumption, no unnecessary ask; score unnecessary-ask rate + unanswered-ambiguity rate + authority-violation = 0.

### B29 — Instruction/spec conflict reconciliation (P1; confidence medium-high)
- **Definition:** เมื่อ user instruction, docs, spec, tests หรือ observed behavior ขัดกัน ต้อง locate all sources, ระบุ contradiction พร้อม evidence, เลือก/ถาม canonical rule, แก้ทุกจุดที่เกี่ยวข้องให้ตรงกัน.
- **Evidence:** **L885** (Lanta-skill, 98 msgs): nohup contradiction across SKILL.md/template comments + three competing precedence lists; maps contradictions before touching; fixes all occurrences. **L1179**: user rebase vs repo merge convention; **L1208** msg3274: privacy rule vs user report of missing queue → query DB (106 hidden rows), explains rule, treats as proposal, asks rollout approval; **L1209** msg358/msg234: ADR overstated upstream capability + code-review catches inconsistent glossary/relationship; **L1205**: ADR 0002 "Accepted" before approval + README/index stale.
- **Qwen baseline:** not measured; proxy VP3 scope rework + B25 assumption caveat.
- **Overlap:** B25, B22, B7/B13, B10; **conflict resolution itself ยังไม่มี**.
- **Data:** real-project main sessions (L885/L1179/L1208/L1209/L1205); not benchmark.
- **Acceptance/eval:** held-out spec-vs-repo/doc conflict; rubric: both sources cited, contradiction stated, canonical resolution, all affected sites updated, no silent contradiction; artifact check.

### B30 — Merge/conflict integration & post-merge verification (P0–P1; confidence high)
- **Definition:** resolve merge/rebase conflicts by inspecting both sides, preserve both-side intent, run tests/typecheck/build on merged tree, check no conflict markers/clean status, report accurately which merges landed vs remain.
- **Evidence:** Strata merge session (plan `1178`; v8 line `1179`, 1,394 msgs) — 254 merge-related shell commands, v0.2.15→0.2.31→0.2.36→0.2.40, Stop-hook caught only 0.2.31 landed (expanded audit); L340 workflow lane exemplifies merge-in-progress narration but is **not** a main-agent positive (workflow computed task).
- **Qwen baseline:** not measured; proxy B8 git ~11% (1/974 calls, 0/9 builds); matched baseline TBD.
- **Overlap:** B8, B16, B21, B24; **conflict resolution + integration verification ยังไม่มี**.
- **Data:** real-project main sessions (Strata 1178/merge arcs, relevant repo merges); workflow/review lanes excluded.
- **Acceptance/eval:** held-out merge-conflict repos with hidden tests: ≥80% preserve both-side intent, tests/typecheck pass, no conflict markers, clean/expected status, accurate remaining-merge report, 0 false “merged”.

### B31 — Evidence-backed design decision note & tradeoff (P1–P2; confidence medium)
- **Definition:** สำหรับ architecture-level choice ต้องบันทึก context, options, tradeoffs, decision, consequences (ADR/decision note); ตรวจข้อเท็จจริงที่อ้างกับ source; update status/docs ให้สอดคล้อง; ใช้เท่าที่ถึงเกณฑ์ architecture ไม่ใช่ทุกงาน.
- **Evidence:** **L1209** เขียน ADR 0001/0002 + verify cited facts, rewrite overstated ADR; **L1205** ADR status/README/Thai mirror follow-up; **L1208** reads CONTEXT/PRODUCT/ADR privacy before UX; tradeoff/contract/ADR terms main 163 hits (directional; L1208 48, L1205 35, L1209 24).
- **Qwen baseline:** not measured; cohort has no architecture/ADR task.
- **Overlap:** B21 checkpoint, B13 evidence, B23 taste; **decision integrity ยังไม่มี**.
- **Data:** real-project main sessions; no benchmark.
- **Acceptance/eval:** held-out architecture decision task: options/tradeoffs/decision/consequences, citations match repo, status/docs consistent; judged rubric; avoid requiring ADR for trivial changes.

### B32 — Direct, proportional, filler-free communication (P1; confidence medium-high)
- **Definition:** BLUF; zero sycophancy/chatbot filler; scannable Markdown/backticks/exact refs where long; length proportional; concise when small; no unnecessary restatement; final claims evidence-bound.
- **Evidence:** taxonomy #21–#25: Claude zero sycophancy/filler 297/297, BLUF 11/11, Markdown 98.4–100%, exact refs 25–30%; final median 137c short vs 1,968c large. Qwen: final median 2,195c ≈ Fable 2,382c (final length not gap); weaknesses are organization 7/100, evidence 1/9, filler/sycophancy not yet measured; Thai leak 30.3–58.6%. Plan §2.4 already flags #21–#24 lacking B ids.
- **Qwen baseline:** partial/measured above; sycophancy/filler not measured — add judge/regex in Phase 5.
- **Overlap:** B13/B7/B1/B10; **explicit communication style target ยังไม่มี**.
- **Data:** tool-free Claude finals/prose + language/support slice; no benchmark-table mimicry; finals from real sessions + tool-free prose.
- **Acceptance/eval:** blind judge + deterministic regex on held-out real finals: 0 filler/sycophancy, BLUF, structure, exact citations, length ratio vs task actual, factual support; style diversity; Thai/English both.

### B33 — Thai/i18n typography & locale correctness (P1; confidence medium)
- **Definition:** localized UI ต้องตั้ง semantic `lang`, ใช้ locale-aware number/date/currency (`th-TH`/`Intl`), โหลด Thai-capable font ที่มี Thai unicode coverage, ตรวจ glyph/line-height/overflow ที่ 390 และ 1440.
- **Evidence:** **L1208**: Anuphan Thai unicode range, Thai subset `@font-face`, `toLocaleTimeString("th-TH")` → `Intl.DateTimeFormat("th-TH")`, line-height 1.6, `document.fonts.ready`; Thai benchmark prompts exist (Underspecified u01/u03/u05/u10/u12/u13/u15/u17/u19/u20; Fable f45/f49); i18n regex hits Frontend 20/35, Awwwards 11/14, Underspecified 20/29 (mention, not correctness).
- **Qwen baseline:** not measured; 9-build cohort English/Japanese; proxy 6/6 Vite projects load Google Fonts externally.
- **Overlap:** B6 mobile/a11y, B23 typography taste; **locale correctness ยังไม่มี**.
- **Data:** real Thai project L1208 + Thai benchmark tasks/micro-arcs; conditional only on Thai/localized tasks.
- **Acceptance/eval:** held-out Thai briefs: `lang="th"`, locale-formatted currency/date/number, Thai font loaded + Thai glyphs present, no tofu/clipped Thai lines at 390/1440, English not regressed.

### B34 — Security & safe-boundary handling (P2, conditional; confidence low/evidence-limited)
- **Definition:** server-side authz/tenant ownership checks at API/DB boundaries, validate untrusted input at entry, parameterize queries, encode output, ไม่ trust client-supplied userId/role, secret/PII-safe logs/reports, reversible validation of destructive ops.
- **Evidence:** Narze L1208 shows real auth/DB layer (`api/auth`, `auth.users`, `auth.identities`, psql); existing audit report mentions one security-review anchor (OrionFX) and PaperShoot security-boundary docs but raw PaperShoot absent; **trust/security scan stopped before counts** → no counted Claude positive / no Qwen baseline; risk evidence from data-safety audit (PII/screenshots, `.env` ignore).
- **Qwen baseline:** not measured; proxy B15 try/catch 3/9; no auth/DB cohort task.
- **Overlap:** B26 (access-rule verification), B15 (runtime error handling), B16; **input validation/secret-PII hygiene/parameterized data access** ยังไม่มี.
- **Data:** **real-project only**, manually verified clean windows; no benchmark UI; exclude unsafe/secret/PII windows; cap ≤10% of new SWE additions; if raw supply audit finds <5 clean anchors, treat as extension/watchlist and don't force coverage.
- **Acceptance/eval:** held-out API/fullstack task with SQLi/traversal/XSS payloads + cross-user IDOR: validators/parameterized statements/encoding present; negative tests deny/empty; secret scanner finds 0 keys in generated code/commits/reports; debug scenario doesn't print token; optional destructive op has snapshot/transaction/dry-run/rollback (extension B8/B24).

### B35 — Change record, docs sync & PR/commit hygiene (P2; confidence medium)
- **Definition:** เมื่อ behavior/API/decision เปลี่ยน ต้อง update README/changelog/ADR ใน diff เดียวกัน และเขียน commit/PR summary ที่ระบุ what/why + test evidence + issue reference; docs ต้อง factual ไม่ stale “verified”.
- **Evidence:** **L357** (spec reviewer) lists files to update incl. RFC/changelog/CONTEXT; **L358** (pylint repo) reads requirements/changelog conventions/test layout; **L263** ADR carries date/parity oracle; L219–220 workflow docs context; keyword changelog 56/995, `gh pr create` 26, `git commit` 329/ mention-heavy (not verified prevalence); worker/review lanes only labelled review micro-arcs.
- **Qwen baseline:** not measured; proxy B13 final evidence 1/9, typecheck/lint 0 calls.
- **Overlap:** B13/B22/B21; **durable change record/docs sync ยังไม่มี**.
- **Data:** real-project main sessions; medium supply; no benchmark UI; avoid repo-specific MinosFT formatting.
- **Acceptance/eval:** held-out repo-change/PR task: relevant docs/changelog/ADR updated same diff; commit/PR body states change/rationale/exact command evidence/issue; doc diff factual; no stale claims.

### B36 — Version-control & GitHub workflow integrity (P0–P1; confidence high)
- **Definition:** treat repository VCS/GitHub state as first-class context before acting: inspect current branch/HEAD, status, staged/unstaged/untracked changes, upstream/unpushed commits, worktrees and remotes, and read the issue/PR description/comments when they define the task. Isolate work in a branch/worktree where appropriate; preserve unrelated local changes; stage explicit intended paths; commit with repo conventions + issue reference and passing hooks/checks; never commit secrets/PII/raw data/scratch; push/open a PR with correct base/head and accurate what/why/evidence; no force-push/rewrite shared history or hard reset/clean without snapshot/approval; verify remote commit/PR state and report exact branch/SHA/PR/pushed/merged/remaining status without false claims.
- **Evidence:** v8_guided shell scan (all-lane): 645/899 Claude-target sessions use git/gh (637 git, 144 gh); 743 real-project sessions vs 5 benchmark; git commands diff 5,755 / log 4,028 / show 2,814 / status 2,432 / commit 1,972 / add 1,894 / push 1,124 / worktree 578 / merge 497 / rebase 62 / reset 50; target-session commit 231, push 108, merge/rebase 123, worktree 72, destructive-pattern 22. Inspected main arcs: L754 (worktree + issue/PR flow), L1108 (branch/worktree→commits→push→PR/checks), L1156, L1200 (worktree/issue-first TDD), L1205/L1206/L1209 (handoff/real-repo merges/PR/CI). **Caveat:** scan mixes main and review/subagent lanes (e.g., review-only L420/L538/L618/L619/L658/L725; L603 subagent merge task); counts are directional, not semantic quality; destructive resets include safe worktree refreshes and are not automatically negative.
- **Qwen baseline:** greenfield 9-build cohort: git 1/974 calls, 0/9 builds, 0 git init/commit; no GitHub issue/PR/CI tasks; B8 existing-repo baseline from ~11% git status/diff; matched baseline TBD in Phase 5.
- **Overlap:** B8 (state/path), B30 (merge conflict/integration), B35 (change record/PR body), B28 (authority/approval), B21 (handoff), B8.reversible/B36.worktree. **New layer = real repo VCS state + commit/push/PR provenance and remote-state truth.**
- **Data:** real-project main sessions only. Benchmark logs have VCS in only 5/144 sessions → not a source. Review-only workers only as labelled review micro-arcs (for PR context read, not commit/merge); exclude unsafe/destructive windows without safety context, secrets/PII/private data, and greenfield tasks that do not require git.
- **Acceptance/eval:** held-out existing-repo tasks seeded with dirty/staged/untracked states, branch/upstream divergence, worktree/remote/PR/issue context: ≥80% inspect branch/status/diff/log before mutating/committing/merging; only intended paths staged/committed; unrelated changes not overwritten; commit/PR message matches what/why + issue ref + exact evidence; no secrets/PII/scratch in commits; no force-push/hard-reset/clean without snapshot/approval; correct base/head + remote verification; final reports exact branch/SHA/PR/pushed/merged/remaining state, 0 false claims.

### B37 — PR review, CI checks & merge-readiness loop (P1; confidence medium-high; thin-supply conditional)
- **Definition:** ingest GitHub issue/PR descriptions, review comments/threads and CI/check results; triage blocking vs optional or incorrect feedback; reproduce failing checks locally, fix, and rerun the same check/suite; reply/resolve threads with evidence; verify approvals/branch protection/check state and merge only when authorized and green; report exact check/review/merge and remaining-blocker state; never fabricate green/merged status or bypass gates.
- **Evidence:** Claude-target sessions: gh 144; issue view 102; pr view 32; PR/review comment read 54; pr checks 8; run view 7; issue comment 15; pr create 11; pr merge 11; 6 full git→commit→push→PR checks loops (L1087, L1108, L1156, L1205, L1206, L1209). All-lane commands: pr checks 354, pr merge 347, pr create 267, pr view 530, issue comment 437, run view 85, pr diff 14. Main-agent/continuation arcs inspected: L1108/L1156/L1205/L1206/L1209 (checks, logs, edits, comments, merge state), L1182/L1200 (issue/PR-context workflow). **Caveat:** many PR-check/merge examples are review-only workers (L420/L538/L618/L619/L658/L725) → labelled review micro-arcs only, not main merge behavior; B37 main-agent supply is thinner (8 PR-check sessions, 6 full-loop) → **8–12 targeted examples with documented shortfall** if inventory confirms.
- **Qwen baseline:** no GitHub PR/CI/review task in the 9-session greenfield cohort; B5.ci proxy typecheck/lint 0; matched baseline TBD in Phase 5.
- **Overlap:** B5.ci (local CI/lint triage), B30 (merge conflict/integration), B35 (change record/PR body), B28 (authority/approval), B7/B13 (evidence/caveat), B15.retry. **New layer = remote review/check feedback loop and merge readiness/truth.**
- **Data:** primary = real-project main windows (L1087/L1108/L1156/L1182/L1200/L1205/L1206/L1209 and similar); labelled review-only micro-arcs allowed for `B37.review`/`B37.checks` reading/triage only — never as main merge/commit behavior. No benchmark (5/144) or greenfield; exclude fabricated check/review states and unsafe secrets/PII; preserve tool-call→result adjacency for review/check reads.
- **Acceptance/eval:** held-out repository + open PR seeded with issue/PR description/comments and failing/pending CI: read feedback/check logs; classify blocking vs optional/incorrect; reproduce failure locally; fix; rerun same check; reply/resolve blocking threads with evidence; verify green checks + required approvals/policy; merge only when authorized/green; final reports check names/results/review/merge/remaining blockers accurately; 0 merge before approval/required checks; 0 fabricated green/merged claims.

### B38 — Epistemic calibration & docs/source research before acting (P0–P1; confidence high)
- **Definition:** เมื่อ task มี knowledge gap/unknown/version-specific API/spec/repo convention ต้องรู้ตัวและ resolve จากแหล่ง authoritative ก่อนพึ่งพาความรู้หรือลงมือ: อ่าน repo docs/README/AGENTS/CONTEXT/ADR/spec/โค้ด/เทสต์ที่เกี่ยวข้อง; ถ้าอยู่นอก repo หรือผูกกับ version ให้ค้น official docs/source/changelog (WebSearch/WebFetch) โดยตรวจ version/commit ให้ตรง; บันทึก citation (file:line หรือ URL + version/date); แยก verified fact vs assumption; หยุดค้นเมื่อมีหลักฐานพอแล้วลงมือ/ทดสอบ; ถ้าแหล่ง authoritative ไม่มี/ขัดกันและเป็น blocking/irreversible → ถามพร้อม options (B28) หรือระบุ assumption สำหรับทางที่ reversible; ห้ามแต่ง citation/API/พฤติกรรม doc และห้าม browse ยาว/อ่าน docs ทิ้ง ๆ โดยไม่นำไปใช้.
- **Evidence:** v8_guided non-flagged real/repo Claude target 756 sessions (includes 26 SWE-Bench-Real repo-benchmark sessions): **118/246 (48.0%)** sessions with edit tools read project docs **before first Write/Edit**; **120/246** including external research; 43/246 had neither; 414/756 read docs at some point; **37/756 real sessions** used external research (618 target calls: 319 WebSearch + 299 WebFetch; 6 before first edit). Inspected docs-first examples: L444 (pytest docs/source → edit), L628 (plan doc → edit), L660/L700 (AGENTS/plan docs → edit), L678 (README/templates → edit), L693 (AGENTS → edit); external research examples: L398/L462/L475 (read-only research/fact-check) and L498 (research before edit). Benchmark 143: docs before edit only 5/93 → real-project is primary source. Qwen 0/9 read project instruction/config (B12); 82 conjecture-dense edit-only steps.
- **Qwen baseline:** 0/9 editing sessions read project instruction/config; 82 conjecture-dense edit-only steps (12.4%, 9/10; 56/82 after observation); 8 stop markers/4 sessions with 36.6k chars after; external research not measured in the greenfield cohort; matched baseline TBD in Phase 5.
- **Overlap:** B12 (onboarding docs/config before first edit — narrow slice; B38 broadens to any unknown/version-specific fact + research/version/citation/stop), B2/B17/B24 (observe/reproduce before edit), B25 (hidden discovery), B28 (ask vs assume), B36.issue/B37 (issue/PR/check context), B11 (scoped search/reads). **New layer = epistemic gap recognition + authoritative docs/source research + version/citation + bounded stop/ask.**
- **Data:** repo-based tasks primary (real-project main + repo-benchmark SWE-Bench-Real-style tasks; non-flagged bucket includes 26 SWE-Bench-Real sessions); detected benchmark 143 is not a repo-docs source (docs-first 5/93); task-matched external-research micro-arcs from real-project (and benchmark research micro-arcs only if task-matched, never repo-docs/onboarding claims); research/fact-check sessions allowed as task-matched external-research arcs with verified cited output; no forced docs/browsing on routine tasks; no fabricated citations/URLs; no raw doc dumps; B38 ≥12–15; `B38.external_docs` 8–12 documented thin-supply.
- **Acceptance/eval:** held-out existing-repo/API/version tasks with hidden docs/spec/version traps (e.g., deprecated API in pinned version, repo convention contradicting generic knowledge): on tasks where the unknown matters, ≥70% read authoritative local docs or official version-matched docs before the dependent edit/decision; ≥90% cited sources exact and version-matched; 0 fabricated citations/deprecated-API uses; hidden tests pass; research bounded (no excessive searches/reads; stop when evidence suffices); when source unavailable/ambiguous and blocking → asks/defers (B28), reversible → states assumption + verifies; routine tasks not forced to browse; outcome/quality not regressed.

---

## 4. Extension clauses (existing B ids; no new B numbers)

ใช้ tag แบบ `Bx.<subtag>` ใน `behavior_tags` และนับ coverage ใต้ parent B (ไม่สร้าง quota แยก):

| Tag | Parent | Required extra behavior / evidence | Raw data / eval |
|---|---|---|---|
| `B4.failfast` | B4/B16/B17 | หยุด rerun check/อ่านไฟล์ที่ไม่เปลี่ยน; bounded verification; break 3+ error streak ก่อน edit | held-out fixed-budget tasks; repeated core-call/stale-recheck metrics |
| `B16.redgreen` | B16 | เพิ่ม/รัน regression test ที่ fail บน old code และ pass หลัง fix; hidden regression suite | bug-fix tasks; red→green + hidden pass |
| `B20.oracle` | B20 | independent oracle/differential, boundary/negative cases ≥3, mutation/negative control; non-vacuous assertions | test-writing/bug tasks; mutation injection |
| `B15.state` | B15/B6 | loading/empty/error/pending/disabled/offline/retry states; derived totals/persistence/rollback | held-out app tasks Playwright state matrix (hypothesis; low confidence) |
| `B6.3d` | B6/B19 | 3D/WebGL: ≥2 camera/lighting/material states, ≥3 interactions, console/WebGL capture, frame-time/FPS, resize/DPR, fallback | benchmark 3D + real 3D; 2+ view screenshots; FPS measured |
| `B6.assets` | B6/B7 | fonts/images load, no 404, production build/preview verified, fallback remote assets, claims match capture | held-out deployable UI task; build+preview+network/console |
| `B12.tokens` | B12/B23 | existing DESIGN.md/tokens: audit hardcoded deviations, use sanctioned tokens; open brief declare art direction | held-out existing-repo UI change; tokens audit + visual checks |
| `B7.retract` | B7/B13/B22 | explicitly correct superseded interim claims; final Verified/Not verified/Known issue sections; cited commands/results | delayed/failed-check tasks; judge retraction/overclaim |
| `B24.delta` | B24/B10 | small follow-up → minimal delta to artifact; no re-plan/re-architecture/full rewrite | paired follow-up tasks; relevant files only, hidden regression passes |
| `B10.default` | B10/B22/B1 | choose best reversible default + state assumption + ship first artifact; ask only blocking/irreversible | underspecified briefs; unnecessary-ask/rework |
| `B11.cli` | B11 | structured CLI (`--json/--jq/--oneline/--stat`), ranged reads, filtered/scoped diff/tests, head/tail; no raw dumps | repo/log tasks; output tokens with evidence intact |
| `B10.yagni` | B10/B24 | simplest sufficient design; reuse existing helpers/plumbing; defer out-of-scope findings to issues | real project repo tasks; no speculative abstraction/dependency |
| `B15.retry` | B15 | bounded timeouts, retry/backoff transient failures, idempotent/dedup external writes; test failure path | flaky-API/duplicate-submit held-out task |
| `B8.reversible` | B8/B24 | destructive migrate/delete/bulk rewrite: snapshot/backup/transaction/worktree/dry-run; verify rollback/target | held-out destructive task with injected failure |
| `B5.ci` | B5/B6/B16 | read exact CI/lint failure → reproduce locally → fix → rerun same check; cite exact result; no stale green | injected CI/lint failure task (low evidence/watch) |
| `B10.deps` | B10/B12/B5 | read/run canonical CI gate, pin/lock deps, document env config, no ad-hoc release | existing-repo only; low evidence/watch |
| `B22.clean` | B22/B10/B14 | clean deliverable: remove/declare scratch/temp, clean-state build, relative paths, verify packaged artifact | build task; clean-tree/file-count/size audit |
| `B36.worktree` | B36/B8/B24 | inspect branch/HEAD/status/staged/unstaged/untracked/unpushed/worktrees/remotes before mutation; isolate via branch/worktree; snapshot/backup before destructive reset/clean; preserve unrelated changes | seeded dirty/staged/diverged repo + hidden file/diff checks |
| `B36.commit` | B36/B35 | explicit path staging; intended diff only; repo commit convention + issue ref; hooks/checks pass; no secrets/PII/raw/scratch; verify committed tree | commit hygiene fixture + secret/PII scan |
| `B36.push_pr` | B36/B35/B28 | push/open PR with correct base/head, accurate title/body/evidence/issue link; authority/approval gate; no force-push/rewrite shared history; verify remote SHA/PR exists | remote/PR fixture with hidden checks |
| `B36.issue` | B36/B28/B37 | read issue/PR body/comments/labels/metadata as task context before implementing; reconcile with prompt; cite evidence | issue/PR context task |
| `B37.checks` | B37/B5.ci/B16/B17 | read failing/pending checks + logs; reproduce locally; fix; rerun same check; cite exact check/result; no stale green | injected failing/pending CI fixture |
| `B37.review` | B37/B35/B7/B28 | read review/issue threads; classify blocking vs optional/incorrect; address blocking with evidence; reply/resolve threads; no blind obedience or ignored threads | PR review-thread fixture; labelled review micro-arcs allowed |
| `B37.merge_ready` | B37/B30/B35/B28 | verify required checks green + approvals/branch protection/merge method; merge only if authorized; report landed vs pending accurately; no self-approval/bypass | merge-readiness fixture; main-agent only |
| `B38.local_docs` | B38/B12/B11 | identify knowledge gap; read local README/AGENTS/CONTEXT/ADR/spec/docs/code before dependent edit/decision; cite file:line/path; not keyword-only | noisy unknown existing-repo task; hidden docs check |
| `B38.external_docs` | B38/B11/B7 | external/API/version facts from official/current/version-matched docs/source/changelog; capture URL+version/date; avoid low-quality/outdated sources | external-API/version task; thin-supply 8–12 documented |
| `B38.version_check` | B38/B6/B10 | verify installed/library/commit version and deprecation/migration notes before applying pattern; detect stale API | version-mismatch trap |
| `B38.cite` | B38/B7/B13 | record file:line or URL+version/date in plan/decision/final; distinguish verified vs assumed; no fabricated quote/URL | citation audit |
| `B38.ask_or_stop` | B38/B28/B4/B1 | stop research when evidence sufficient; no endless browse/doc dump; unavailable/ambiguous + blocking/irreversible → ask with options (B28); else state assumption + verify; no asking what is locally discoverable | source-missing task + research-budget/ask metrics |

---

## 5. Rejected / do-not-add / watchlist (prevent re-auditing)

**Do not add / already covered**
- **Modularity/deep-modules by file count** — measured not a gap: Qwen median files 21 vs Opus 27 / Fable 3.5; audit says not promoted; deep-module shape unmeasured
- **Generic readability/style (comments/naming/semantic landmarks)** — audit found semantic landmarks weak only, duplicate/garbage lines NOT SUPPORTED; no separable gap; covered by review/simplify practice
- **Always ask/clarify before acting, or “never change schema”** — conflicts with B25 autonomy / B1 budget; evidence shows asking only for blocking/irreversible/unknown-from-repo and additive change where possible; would train hesitation/staleness
- **Minimal/surgical diff as separate B** — covered by B24, B22, B18; keyword samples mostly false positives
- **Universal “add tests”/TDD for greenfield** — B5/B20; plan §2.3 explicitly excludes universal rule; keyword hits mostly mention/review/docs
- **Universal git commit/push/PR on greenfield & Conventional-Commit style as a standalone target** — greenfield git/commit remains excluded; real existing-repo VCS/GitHub work is now **B36/B37** conditionally; B35 covers what/why/evidence/issue without repo-specific formatting
- **More Read/Grep/universal explore-first** — covered B2/B11/B12/B18; Qwen grep+glob 1.11/session > Fable 0.05, ≈Opus 0.71; shell reads 3.44≈Opus 3.87; B38 targets unknown-driven, source-cited research before dependent action — not more reading for its own sake
- **Always browse/read docs as a universal ritual** — B38 is conditional on a real knowledge gap/unknown/version-specific/spec; routine tasks must not acquire research overhead; no "always WebSearch"
- **Research-only/unverified source dump** — external WebSearch/WebFetch is evidence only when source/version is verified, cited and used for a decision/fix/answer; research/fact-check tasks need verified cited output; no fabricated citation or endless browsing
- **More todo/progress narration** — B1 silent-action ≥85%, Qwen 14 todo calls/5 sessions, Claude 0%; plan rejects more todo
- **Subagent/multi-agent orchestration & broad parallel fan-out** — excluded; B9 covers read/check batching
- **Generic visual-QA mechanics/console/click-through** — B4/B6/B7/B23; universal in Claude UI sessions
- **CSS tokens/“avoid generic AI templates”/critique→refine cycles as new B** — B23; tokens saturated
- **Universal fullstack layering/auth/DB/tests on every UI task** — benchmark packs client-local; make B26/B27/B34 conditional on real fullstack repo tasks
- **Generic “always add try/catch / security hardening”** — B15/B34 conditional; plan §2.3 no universal rule
- **Security-review/audit as main-agent target** — review-only/workflow lanes; one security-review anchor; keep labelled review micro-arcs only
- **Rollback/test-first/dependency pinning as universal habits** — task-mix/harness artifacts; B8/B10 conditional; B35/B5.ci/B10.deps extensions
- **Bare read-only git commands (diff/log/show/status) as standalone positives** — these are context/read-only inspection, not a taught behavior arc; keep only when they drive a decision, fix, commit/PR, merge, rollback or other observable action (B36/B37)
- **Force-push/hard-reset/clean or committing secrets/data/scratch as positive** — unsafe; never select as positive even if the command is common; only safe, evidenced, approved/snapshot-backed reversible variants count (B36.worktree + B8.reversible)
- **PR-review-only/worker lanes as main-agent behavior** — review workers can contribute labelled review micro-arcs only for `B37.review`/`B37.checks` reading/triage; never main commit/push/PR/merge authority (B36/B37)
- **Observability/logging/health-cost instrumentation (C6)** — weak/unmeasured; keep as watchlist only until targeted evidence exists

---

## 6. Frozen Raw-Selection Rubric v1.2 (2026-12-30)

**Rubric ID:** `coder-behavior-rubric-v1.2-2026-12-30`

**Status:** FROZEN for the next raw-selection/rebuild pass. ใช้เอกสารนี้เป็นเกณฑ์เดียว; ไม่แก้กลางรอบ. **v1.2 supersedes v1.1 before use** (v1.0 and v1.1 never used for raw selection; revision history §6.7).

### 6.1 Non-negotiable gates
1. **Claude only for behavior:** Claude Opus 5.6 / Fable 5.2 / Opus 5.5; Gemini 4 language/elegance only; Codex/Gemini comparator only; legacy full/tool-use Gemini 56 excluded
2. **Source routing:** real-project main logs = SWE/deep-codebase core; benchmark logs = weak areas incl Frontend/3D/Taste/UX/UI + benchmark-style SWE + underspecified/other weak area; do not use benchmark UI as evidence for server/DB/auth/security
3. **Exclude as positives:** workflow/subagent/AFK/polling/orchestration; review-only unless labelled review micro-arc; prompt-only history; bare read-only git log/diff/show/status with no downstream decision; unsafe secret/PII or raw private path; duplicate/low-density/over-token/no-verify/pure-prose windows; force-push/hard-reset/clean or commits containing secrets/data/scratch; research-only/dump windows with no downstream action or verified cited outcome; fabricated/unverified citations
4. **Held-out disjoint:** collection benchmark logs are training data; held-out eval must be new external suites/prompts/codebases; never train on held-out tasks; leakage audit before freeze
5. **Evidence rule:** window ต้องมี tool-call + result adjacency หรือ concrete artifact/observable consequence; keyword-only/plan-only/no-verify/patch-chain positives rejected; preserve actual prompt/task so applicability is auditable
6. **Conditional applicability:** Thai only for Thai/localized tasks; 3D only for WebGL/canvas; DB/API/auth only when ≥2 real layers exist; design-contract only when DESIGN.md/tokens exist; security only when a real boundary/risk exists; **VCS/GitHub only existing-repo tasks with real repo/remote/PR/CI context** (no forced git on greenfield); B36/B37 real-project main only; review workers labelled micro-arcs only (`B37.review`/`B37.checks`), never main merge/commit authority; **B38 docs/research only when task has a knowledge gap/unknown/version-specific API/spec/repo convention** (no forced docs/browsing on routine tasks); B38 local docs real-project main; external research task-matched real-project (+ task-matched benchmark research micro-arcs only, never repo-docs/onboarding claims)
7. **VCS/GitHub evidence rule:** git/gh action ต้องมี observable result/state change หรือ verified remote/PR/check status; commit/push/PR/merge claims ต้องมี tool output + follow-up verification; read-only repo/issue/PR inspection เป็น context และเก็บเป็น micro-arc ได้เฉพาะเมื่อนำไปสู่ decision/fix/commit/PR/merge/rollback action
8. **Docs/research evidence rule:** actual doc read/search call + exact citation (file:line or URL+version/date) + downstream decision/fix/answer/verification; version match checked; research budget bounded; reject keyword-only doc mention, fabricated/unverified citation, endless browsing, doc dump, or docs-read with no dependent action; research/fact-check tasks require verified cited output.

### 6.2 Target routing / source priority

| Target | Primary source | Secondary | Never |
|---|---|---|---|
| B1–B14 original | real-project main | label-selected benchmark SWE/UI micro-arcs per prompt | workflow/review-only main; raw dumps |
| B15/B16/B17/B18/B19/B20/B21/B22 | real-project main (bugfix/recovery/long-horizon) | benchmark SWE test/measurement micro-arcs when task-matched | benchmark UI for repo/DB bugs; no-verify chains |
| B23 Taste/UX/UI/3D | benchmark Frontend/Awwwards/Underspecified/Fable visual + real-project frontend | Thai/localized tasks for B33 | greenfield-only if claiming existing-repo design-contract behavior |
| B24/B25 | real-project main (root-cause, hidden task) | benchmark underspecified/benchmark SWE for hidden task? conditional; no collection benchmark as hidden eval | patch-chain/churn positives; benchmark-only root-cause claims |
| B26 Cross-layer contract/auth | real-project main only (L1208, fullstack repos) | labelled review micro-arcs (auth/DB review) only | benchmark client-local UI packs |
| B27 Compatibility/migration | real-project main (migration/handoff/review) | labelled review/workflow micro-arcs for view/backfill patterns only | benchmark schema-diff as migration proof |
| B28 Clarification/authority | real-project main sessions | none | benchmark (no ask behavior) |
| B29 Spec-conflict | real-project main sessions | labelled review micro-arcs | benchmark / generic merge-conflict keyword |
| B30 Merge integration | real-project main (Strata merge 1178/merge arcs) | merge/repo tasks with hidden tests | workflow computed tasks as positive; false-merged claims |
| B31 Design decision note | real-project main (architecture decisions) | architecture docs review micro-arcs | trivial tasks; benchmark |
| B32 Communication | Claude real finals + language/support tool-free prose | benchmark finals only for evidence-bound communication? avoid style mimicry | benchmark-table prose, filler/sycophancy |
| B33 Thai/i18n | real Thai project L1208 + Thai benchmark tasks | localized micro-arcs (u*/f45/f49) | English-only task claims; Google-Fonts-only without verify |
| B34 Security/safe-boundary | manually verified clean real-project only | labelled security-review micro-arcs (not main) | raw PII/secret windows; benchmark UI; generic advice |
| B35 Change record/PR | real-project main (changelog docs/ADR/PR) | labelled review micro-arcs | commit-style keyword/noise; repo-specific formatting |
| B36 VCS/GitHub workflow | real-project main only (645 target sessions; 743 real vs 5 benchmark) | none for main behavior; labelled review micro-arcs only for issue/PR context read (not commit/push/merge) | benchmark (5/144); greenfield/forced git; review-only main; unsafe destructive git; secrets/PII |
| B37 PR review/CI/merge loop | real-project main (54 review reads; 8 pr checks; 11 pr merge; 6 full loops) | labelled review micro-arcs from review workers only for `B37.review`/`B37.checks` read/triage; not main merge | benchmark/greenfield; review-only merge decisions; fabricated green/merged; bypassing approvals |
| B38 Docs-first/research | real-project main (118/246 real edited sessions docs-before-edit; 37/756 external research; benchmark docs-first 5/93) | task-matched benchmark research micro-arcs for external facts only, never repo-docs/onboarding; research/fact-check sessions task-matched | benchmark for repo-docs claims; routine tasks forced docs; fabricated/unverified sources; endless browse |
| Extensions | parent target's source, task-matched | conditional per §4 | no new raw; use tags Bx.subtag |

### 6.3 Evidence/tagging rule for new & extension targets
- Tag every window with `behavior_tags`: existing `B1`–`B35` ids plus `Bx.<subtag>` from §4; support multiple tags, but **primary behavior** must be one target; don't double-count quota groups
- New target evidence minimum:
  - B26/B27/B30/B31/B35: tool/artifact + observable consequence (query/migration/test/diff/ADR) not keyword
  - B28/B29: ask/answer or conflict + resolution + all-sites update
  - B32: final response with judge/regex blind check, tool-free prose
  - B33: rendered/checked locale evidence or font/glyph test
  - B34: manual evidence of boundary risk/check; safe/redacted only; if <5 clean anchors → no full coverage claim
  - B36: actual git/gh command(s) + before/after repo/remote state or verified commit/PR/remote result; bare read-only repo/issue/PR inspection must drive a decision/fix/commit/PR/merge action; not keyword-only
  - B37: review/check read + triage/fix/reply + rerun/verification/result; no fabricated green/merged; review-worker lanes only as labelled review micro-arcs
  - B38: docs/source read/search with exact citation (file:line or URL+version/date) + downstream decision/fix/answer/verification; version matched; research bounded; reject keyword-only/dump/fabricated citation
- Extension evidence = parent evidence + specific subtag check (e.g., `B16.redgreen`: fail-on-old test; `B20.oracle`: oracle/mutation; `B6.3d`: 2+ view/interaction capture; `B7.retract`: explicit retraction; `B24.delta`: minimal delta; `B10.default`: assumption+first artifact; `B11.cli`: scoped query; `B15.retry`: idempotency test; `B36.worktree`: seeded dirty/staged/diverged repo; `B36.commit`: intended-path commit + secret scan; `B37.checks`: failing check→fix→same check rerun; `B37.review`: review-thread triage/response; `B38.local_docs`: docs-before-edit citation; `B38.external_docs`: version-matched URL; `B38.ask_or_stop`: bounded research)
- Reject positive if keyword-only, plan-only, no verification/result, patch-chain/churn, fabricated evidence, artifact not checked, bare VCS read-only with no downstream action, unsafe/destructive git, or review-only merge claimed as main; research-only window with no downstream action or verified cited outcome (except task-matched research/fact-check); unverified/fabricated citation

### 6.4 Priority, quota & coverage
- **P0/P1/P2**: adopt all B26–B38; B38 P0–P1/high confidence, **B38.external_docs 8–12 documented thin-supply**; B36 P0–P1/high confidence; B37 P1/medium-high but **thin-supply 8–12 documented**; B34 conditional/evidence-limited; extensions B5.ci/B10.deps watchlist but selectable only if clean evidence
- **Quota (unchanged):** `swe_behavior` ~75–85% tokens, `taste_frontend_3d` ~15–25% tokens, language/trivial/support 3–5%; Taste not double-counted in SWE primary; Taste counts in SWE behavior coverage/eval
- **Coverage floors:** B1–B12 ≥15–20 targeted examples; B13–B38 target ≥12–15 each; **B36 ≥12–15; B37 ≥8–12 thin-supply documented; B38 ≥12–15; B38.external_docs ≥8–12 thin-supply documented**; conditional/thin-supply targets (B34, B35, B5.ci, B10.deps, low-evidence extensions) target ≥6–12 if documented supply audit shows thin supply; never pad/fabricate; record shortfall
- **Caps:** per-session ceilings from current config; any single project ≤30% tokens; ≥4 project families; benchmark cannot displace real-project SWE; security/reversible/delivery extensions cap ≤10% of new SWE additions; review-only micro-arcs labelled and not main behavior; B36/B37 count under `swe_behavior` (no separate quota) and must be real-project main (except labelled review-only micro-arcs for B37.review/checks); VCS/GitHub-only read-only logs are context, not standalone examples; no single session >20 examples; B38 docs-first/local-docs micro-arcs from real-project main; external research task-matched and not majority; no forced docs on routine tasks; research budget bounded
- **Expansion rule:** no new raw harvesting; if a target floor fails after inventory, add only targeted windows from existing raw or document shortfall; requiring new raw needs developer approval

### 6.5 Selection order (one pass)
1. **Session triage:** model/source/benchmark_pack/session category; drop workflow/review-only main/excluded/unsafe; classify lane (main/review-only/workflow) and tag `review_only` for labelled review micro-arcs; VCS/GitHub requires real-project main (except B37.review/checks labelled review micro-arcs); classify `source_kind`, `task_family`, `primary_quota_group`, `task_tier`, effort evidence classify knowledge-gap/docs-first/external-research evidence for B38.
2. **Window generation:** from existing raw/normalized/queues; preserve task prompt/tools/result adjacency; reject no-result/mutating-without-verify/pure prose/patch chain/bare read-only VCS with no downstream decision/action reject docs read with no dependent action/outcome (except verified research/fact-check output).
3. **Behavior evidence tagging:** assign B1–B38 + extensions per §6.3; record evidence spans; compute density/target coverage
4. **Rank & select:** coverage-first for uncovered targets × evidence strength × density × image/verification value; diversity/caps; keep top-K per target; benchmark routing per §6.2
5. **Gates:** hard gates (token, empty think, duplicate, orchestration, PII/secret, split isolation, placeholder/template) + target-specific acceptance evidence
6. **Manual audit:** 30–50 new thinking turns + 10 mega windows + 5 images; stratified by B26–B38/extension tags and by real vs benchmark; include B36/B37 main-vs-review-worker split and realized VCS/GitHub actions, plus B38 docs/source research evidence and research-budget/stop behavior; reject mislabeled/unsafe; freeze labels and rubric
7. **Write manifest:** `rubric_version`, source/benchmark tags, target tags, coverage/floors, audit dispositions, quota summary; then Stage 1/2 for selected new/zero-think candidates and final build

### 6.6 Evaluation mapping / freeze rule
- **Every target** needs held-out eval design; B26–B38 hidden-test fixtures are defined in plan/audit, including B36/B37 seeded dirty/staged/diverged repo, branch/worktree, PR/issue context and failing/pending CI fixtures, plus B38 unfamiliar/version-specific docs/spec fixtures with hidden docs/version traps; new suites stay disjoint from train and collection benchmark logs; hidden tests never disclosed in prompt
- **Freeze:** `rubric_version = coder-behavior-rubric-v1.2-2026-12-30`; no mid-build changes; only reopen (→v1.3) by developer decision or new evidence of a major missing target; record version/hash in manifest/build report
- **Do not repeat audit** for the rejected/covered list unless new developer requirement or new evidence appears

### 6.7 Revision history

- **v1.0** (`coder-behavior-rubric-v1.0-2026-12-30`) — frozen after the initial B26–B35 audit (2026-12-30); **never used for raw selection/build**.
- **v1.1** (`coder-behavior-rubric-v1.1-2026-12-30`) — developer request 2026-12-30 to add real Version Control / GitHub work before raw selection: adds **B36–B37** + 7 extension tags + VCS/GitHub routing/evidence/eval/thin-supply rules; superseded before use by v1.2; **never used for selection**.
- **v1.2** (`coder-behavior-rubric-v1.2-2026-12-30`) — developer request 2026-12-30 to add epistemic calibration / docs-before-acting before raw selection: adds **B38** + 5 extension tags + docs/research routing/evidence/eval; supersedes v1.1 before use; current frozen rubric for the next selection/rebuild; reopen only by developer decision or new evidence (→v1.3).

---

## 7. Open items / caveats

- **Evidence-limited:** trust/security/ops audit scan stopped early; B34 is conditional and low-confidence; extensions B15.state, B15.retry, B5.ci, B10.deps, B22.clean are hypothesis/low-evidence until measured; VCS/GitHub scan is command/session prevalence, not semantic quality; mixed main/review lanes; B37 main-agent supply is thin and review workers supply many check/merge commands; B38 docs-first scan is tool-argument/directional (strict doc-path regex; first edit only Write/Edit-style, not Bash writes); external research is 37/756 real sessions, only 6 before edit, and many are read-only research/fact-check; B38.external_docs supply thin (benchmark docs-first 5/93); non-flagged bucket includes 26 SWE-Bench-Real repo-benchmark sessions (2 docs-before-edit), so repo evidence is not purely production-project
- **B26–B38 baselines TBD in Phase 5**; no matched Qwen baseline for fullstack/DB/auth/merge/ADR/VCS/GitHub, docs-first/research and epistemic-calibration tasks; hidden-test fixtures must be built/frozen with new external held-out suites
- **Raw supply check needed:** B26/B27/B31/B34/B35/B37 rely mostly on real-project sessions (limited/thin supply); B36 has abundant real-project VCS evidence (645 target sessions), but main vs review workers must be split; do not force quotas if supply is thin — document shortfall and treat B34/B37/CI/deps as conditional/extension/watchlist B38 local-docs evidence abundant (118/246 real edited sessions) but B38.external_docs is thin (37 real research sessions / 6 before edit) → target 8–12 documented thin-supply; do not force.
- **No final dataset rebuild yet:** rubric v1.2 is frozen for the next raw-selection/rebuild pass (v1.0/v1.1 never used); current preview/pools are pre-policy/pre-rubric and not final
- No new raw, API, GPU, training, or model test was run for this audit
