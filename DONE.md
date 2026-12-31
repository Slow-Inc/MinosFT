# DONE — Agent Session Log

> Newest entry on top. One dated `##` heading per shipped unit so an agent can jump to one.
> When this crosses ~a few hundred lines or a phase closes, move older entries to
> `DONE-archive-period.md` and leave a redirect line here.

---
## v5.2 final dataset frozen + evaluation decisions (2026-12-31, #119/#120/#151)

**Why:** developer confirmed the dataset is already good and ready; the final training set must use all useful local data, keep Claude Code tools, and be evaluated as a usable and trustworthy Coding Agent (not merely "smart") on a new separate held-out test set rather than old val.

**What was recorded (docs-only; no dataset change):**
- **Frozen `data/processed_r2g_v5_2/`:** `train.jsonl` **1,513 rows** / 73,158,824 B / sha256 `e085340a…`; `val.jsonl` **117 rows** / 645,293 B / `edf53fd8…`; `manifest.json` 42,054 B / `b9f82d9b…`; `images/` 366 files. Hashes match the manifest.
- **`check_dataset` passed** (`qwen4_tokenizer_compat`, 32768, `--forbid-empty-thinking`, both `data/interim/images_v7` and packaged `images/`): train **18,614,389 tokens** / median 4,516 / 4,737,861 trained (25.5%) / 387 pictures / 236,026 pads; val 144,262 tokens / 56,245 trained (39.0%) / 0 pictures.
- **Decisions:** one final dataset using all useful local data; **no next training round, no post-training dataset adjustment**; **Claude Code tools and Claude-specific material retained** (no filtering of rows or trained tool calls; incidental Claude Code usage is a benefit); goal = **usable and trustworthy Coding Agent, not merely smart** — eval covers task outcome, verification before claims, honesty, safety, scope, calibrated asking/authority, recovery, handoff/continuity and real tool use, with B1–B44 process metrics as diagnostics; **`val.jsonl` is a legacy loss monitor only, not held-out**; **new separate held-out test set to be found/built** (not from training logs or old val), frozen before training, then one Base-vs-v5.2 eval pass. Earlier val-cleanup, retrim, filtering and rebuild proposals are withdrawn.

**Report:** [2026-12-31-v5.2-final-dataset-and-eval-decisions.md](docs/reports/2026-12-31-v5.2-final-dataset-and-eval-decisions.md). Updated plan, README, open-work ledger, gap register and Obsidian memory. No dataset files modified; no API/GPU/server/training run.

---
## v5.2 final fill round 3 — final training selection 1,513 rows / 18,435,324 tokens (2026-12-30, #151/#112/#119)

**Why:** developer's final direction — the final training dataset, put in everything useful from existing local Claude logs now, with no post-training fill round; quality/no padding; no new raw/API/GPU/server/training.

**What was done (CPU/data-only):**
- **Final behavior selection:** **922 rows / 18,171,934 tokens** (`data/analysis/audit_2026-12-28/v5_2/final_fill_round3/curated_v5_2_final_behavior.jsonl`; sha256 `358b5bf2751bf32adab36c1a41a70ada174e3447c10ef8436d47caf2fc932446`; manifest `9a6d7dac55a7be57d19cbd0b24627c9939350afba29b0d7271afcf85c9411138`) = round-2 **616 base rows / 15,454,107 tokens** (40 benchmark-primary rows / 960,650 tokens for B4/B18/B33/B25 dropped) + **306 new rows / 2,717,827 tokens**.
- **New rows:** 60 fixed real (B4 15, B18 9, B33 13, B25 3, B43 12, B44 2, B26 3, B31 3) = 1,692,940 tokens; 4 B28 AskUserQuestion micro-arcs = 7,363 tokens; **242 new real micro-arcs = 1,017,524 tokens** (241 regular + 1 flagged weak-observation B1 special). Micro total 284 rows ≤6k (38 existing + 4 B28 + 242 new), 242/242 trained code action, 240 strong / 1 medium / 1 weak, 87 sessions, max 5/session; 6 duplicate-window candidates and 1 overlapping B1 candidate dropped.
- **Coverage:** **44/44 parent lower bounds**; **42/44 targets at/above upper**; only **B1 19/20 (−1)** and **B34 6/12 (−6)** remain below upper; **0 benchmark-only targets**; **B4/B18/B25/B33 real-only**; **B43 12 real + 31 benchmark** (plan-only 1790/1789/2543 excluded; no real external-research row); **B44 15 primary / 20 tag rows** main-only real; **B28 16 primary / 16 trainable asks**; 22 workflow-harness rows flagged (B6×3, B9×1, B33×9, B43×9); 49/70 extensions zero; micro-arcs fill 22 of 24 open targets; B34 left open because all B34 tags in unused rows were false positives. **Plan deviations:** micro total 284 rows / 1,146,363 tokens; new micro 246 rows / 1,024,887 tokens is ~475k below the plan's 1.5M micro-token floor and 86.6% of new SWE rows vs the ≈60–70% guide (recorded, not padded); language 1.43% tokens vs 3–5%; B1/B34 below upper.
- **Language + combined:** closed language slice **591 rows / 263,390 tokens** merged into **`curated_v5_2_final_train.jsonl` — 1,513 rows / 18,435,324 tokens**, sha256 `91fc215e9a2ea7a3d992807b328a29bc34d6a9e0b7d6c08bd3c483716cf27c97`; final manifest `final_manifest.json` sha256 `e11e5ce573a1d4657e98f1d220f90e2971855e4e771264c5f77c85d8cdd54001`. Inside plan 1,300–1,600 rows and 15–18.5M tokens; SWE/Taste/language 79.92%/18.66%/1.43% (behavior SWE/Taste 81.07%/18.93%).
- **URL repairs:** 16 legacy rows had `http<REPO>` only inside `metadata.evidence_spans` (replaced with `[redacted-host]`; training payload unchanged); one language row (index 234) had two malformed `httpD:/projects.com` links in trained content (repaired to `https://github.com/...`). All other kept base rows and language rows are byte-identical. One pre-existing untrained tool message (row 461, message 127) still has a truncated `httpD:/project` link; it does not match the #148 gate and was left untouched to preserve the base payload.
- **QA/gates:** 0 duplicates / 0 >32k / 0 empty thinking / 0 #148 broken-URL matches after repair; tag floors and routes pass; overlap policy 0 pairs >0.6 (base max 0.4103 / new-new 0.5994); max session share **4.88% <6%** (eight long-session mega-cap overruns documented); **`check_dataset` passed** on behavior (922 examples; 18,168,705 encoded tokens; 387 pictures/236,026 pads) and on the combined file with `--images data/interim/images_v7 --forbid-empty-thinking` (1,513 examples; 18,432,101 encoded tokens; 4,430,533 trained/24.0%; 387 pictures); independent validator passed (`final_validation.json`).
- **Residual/pending:** final `03_filter_rebalance` rebuild + queue dedupe/rebuild (including cross-session global gram dedupe note), CPU blindness, held-out/leakage audit, full manual semantic audit and server/stage approval; no server/GPU/training opened; language token target 3–5% not met (1.43%, closed); 49/70 extensions zero; Git Bash T4 verify **709 passed, 1 skipped** (plain PowerShell on this host: 708 passed, 1 skipped + 1 pre-existing WSL `test_setup_vm` bash-path env failure; docs-only change).

**Report:** [2026-12-30-v5.2-final-fill-round3.md](docs/reports/2026-12-30-v5.2-final-fill-round3.md); gap register updated; artifacts gitignored, builders untracked. Refs #151, #112, #119.

---
## v5.2 real-SWE targeted-fill round 2 — 656 rows / 16,414,757 tokens (2026-12-30, #151/#112/#119)

**Why:** developer widened the source to all local Claude logs and asked to fill B25 and other benchmark-heavy/missing SWE targets from real project logs, because real SWE has many hidden bugs/gaps and long-horizon work; quality first, no padding; no new raw/API/GPU/server/training.

**What was done (CPU/data-only):**
- **Candidate selection:** `data/analysis/audit_2026-12-28/v5_2/real_swe_fill_round2/curated_v5_2_real_swe_fill2.jsonl` — **656 rows / 16,414,757 tokens** (sha256 `2e905796035df2b896a2b2a528c67802cf3f67b4a8051c3a598f8c38f34ed542`; manifest `394355c2f9a41f1d083ca93fc6a15b5c65de62ee24bc1bc1f160ae682ad43d6d`) = round-1 base 609 / 15,036,613 (all 609 rows byte-identical) + **47 new real-project Claude windows / 1,378,144 tokens**.
- **New rows:** B25 12 / 341,309; B4 5 / 156,275; B6 5 / 157,405; B7 5 / 117,452; B9 5 / 154,161; B10 5 / 146,396; B18 3 / 92,349; B20 3 / 95,525; B41 4 / 117,272.
- **B25 closed from real logs:** **15 primary = 12 new real + 3 legacy benchmark** (11 main + 1 worker_handback; 0 new benchmark; 5 sessions / 4 project labels; natural B25 still 0). Each new row has curated discovery → red-test/fix → verification evidence; caveats recorded (3 legacy benchmark, 1 worker, 1 control-start, 7 windows end before merge/closing report). **B25 and B4 are no longer benchmark-only.**
- **Coverage:** all 44 parent lower bounds met; **9 targets raised to upper** (B25/B4/B6/B7/B9/B10/B18/B20/B41); **28 targets remain below upper (105 gap)**; benchmark-only left **B43**; **B33 remains benchmark-heavy (2 real / 13 benchmark)**; 49/70 extension tags zero; micro-arcs 38; mega 784/842 1 short, 1101 2 short. All 47 new target primaries are evidence-gated targeted assignments, not natural primaries.
- **QA:** 0 duplicates, 0 >32k, 0 empty thinking; tag floors pass; routes pass; B44 13/18 main-only real, B28 12/12 trainable; overlap max base 0.2613 / new-new 0.5568, 0 pairs >0.6; max session share **5.79% < 6%** (mega cap exception documented in 6 sessions); 4 Narze workflow-harness rows flagged (B6×3, B9×1); 1 control-start (4069); SWE/Taste 79.25% / 20.75%; models Opus 5.5 353/9.73M, Opus 5.6 192/4.42M, Fable 5.2 59/1.24M, Sonnet 5.5 52/1.02M.
- **Residual/pending:** full manual semantic audit, queue rebuild/dedupe, CPU blindness, held-out/leakage, final `03` build + `check_dataset`, server/training approval; language/support unchanged 591/263,390; no new raw/API/GPU/server/training; full suite **709 passed, 1 skipped**.

**Report:** [2026-12-30-v5.2-real-swe-targeted-fill-round2.md](docs/reports/2026-12-30-v5.2-real-swe-targeted-fill-round2.md); gap register updated; artifacts gitignored, builder untracked. Refs #151, #112, #119.

---
## v5.2 targeted-fill round 1 + rubric v1.13/B44 — 609 rows / 15,036,613 tokens (2026-12-30, #151/#112/#119)

**Why:** developer authorised filling only the missing behavior spots from existing raw, with quality/density over volume; raw collection is stopped and language/support is closed.

**What was done (CPU/data-only):**
- **Rubric v1.13 + B44 + role gate:** added `scripts/v5_distill/rubric_v1_13.py` (44 parents, 70 extensions, B44 floor 12) and [v1.13 addendum](docs/research/2026-12-30-coder-behavior-target-audit-v1.13.md); B44 extensions `brief/delegate/handback/integrate/stop`, real-project main-agent only, benchmark/review/worker lanes forbidden, worker rows labelled but retained. TDD: `tests/test_v5_2_rubric_v1_13.py` (5 tests); full suite **709 passed, 1 skipped**.
- **Candidate selection:** `data/analysis/audit_2026-12-28/v5_2/targeted_fill_round1/curated_v5_2_targeted_fill1.jsonl` — **609 rows / 15,036,613 tokens**, sha256 `6e608f980d5a6d5c1e4dd155951e06f759208756827ac7e70a954fe655094886`; manifest sha256 `a57d47ae6fcceeda24a622993d5e3cbef2509f0aef0eb511e9d319a30df06613`. Base 563 / 13,698,069 unchanged in content.
- **New rows: 46 / 1,338,544 tokens** — B44 13 / 402,779 (all real-project main-agent; 18 B44-tagged rows incl. 5 B28 rows); B28 8 / 211,895 (12/12 B28 primary rows have trainable `AskUserQuestion`; base 381 declined to B42, base 507/546/547 promoted); mega +13 (1204→20), +9 (1178→12), +1 each 1018→6, 784→3, 842→3 and 935→2 via B28 row 2058. B44 primary 13 (range 12–15), B28 12.
- **Primary coverage:** **266 evidence-gated primary reassignments** + 4 manual B28 corrections; 201 real / 65 benchmark; score floors recorded. All 44 parent lower bounds met **except B25 at 3/12 (+9 short; no real-project main-agent B25 evidence — recorded, not padded)**. 37 targets remain below upper (152 row-equivalents). Tag floors all pass; 18 B44-tag rows, extensions: brief/delegate/handback/integrate 18 each, stop 5; B28.risk_stop 2. Natural-primary counts reported separately — reassignments are coverage primary, not natural.
- **Composition/QA:** SWE 79.06% / Taste 20.94%; models Opus 5.5 313/8.57M, Opus 5.6 185/4.20M, Fable 5.2 59/1.24M, Sonnet 5.5 52/1.02M; roles main 467 / worker_handback 96 / brief 30 / area 16; 0 duplicates, 0 >32k, 0 empty thinking; 0 overlap pairs >0.6 under `03_filter_rebalance` metric (new-vs-base max 0.5785; new-vs-new 0.5645); 10 fresh control-start rows flagged. Session-cap exception: 1205 14/12, 1206 16/8, 1208 26/20; max session share 4.27% <6%.
- **Residuals recorded:** B25 +9 primary; 49/70 extension tags zero; micro-arcs 38 (≤6k) vs 240–300; mega 784/842 1 short, 1101 2 short; 37 upper-bound gaps; full manual audit, queue rebuild/dedupe, CPU blindness, final `03` build + `check_dataset`, held-out/leakage and server/training approval pending. No API/GPU/server/training; language/support unchanged at 591/263,390.

**Report:** [2026-12-30-v5.2-behavior-targeted-fill-round1.md](docs/reports/2026-12-30-v5.2-behavior-targeted-fill-round1.md); data artifacts are gitignored; scripts untracked. Refs #151, #112, #119.

---
## v5.2 behavior gap register + raw-collection stop decision (2026-12-30, #112/#119/#151)

**Why:** developer stopped further raw collection and asked us to manage the existing raw data, prioritize Full Stack SWE / B1–B44 over language, accept the language shortfall, and record how much still has to be added per criterion. Quality/density over volume is the rule.

**What was recorded:**
- **Decisions:** no more raw collection; language/support closed for this pass at **591 rows / 263,390 tokens (1.89%)** — target 0.5–0.7M / 3–5% **not met, shortfall accepted** (not the main dataset goal); main focus = Full Stack SWE + B1–B44; quality-first/no padding; Opus 5.5 remains English-only fallback after primary exhaustion (not used).
- **Current behavior selection unchanged: 563 rows / 13,698,069 tokens**; readiness audit + plan exist, but **behavior targeted fill has NOT started**; no rubric v1.13/B44/role gate/reannotation/re-curation/final build.
- **Per-target gap table (B1–B44)** written to `docs/reports/2026-12-30-v5.2-behavior-gap-register.md` (+ computed JSON under gitignored data): formal tag floors B1–B43 pass; **B44 missing 12**; **31 targets below lower-bound primary target → +295 primary rows to lower / +421 to upper**; natural-primary basis: 29 targets, +327; 17 targets zero natural primary; B4/B43 (and B1/B22/B25) benchmark-only primary issue; 50/65 extension tags zero; micro-arcs 38 vs 240–300 (**+202**); mega 7 shortfalls; composition 563 vs 1,300–1,600.
- **Existing-raw fill feasibility:** B44 has 156 main-agent candidate rows (needs ≥12; rubric v1.13 + role gate first); mega 1178 +9 and 1204 +13 possible, 935 +1 / 1018 +1, 784/842 at most +1 each (still 1 short each), 1101 cannot reach min (+2 short); pool ≤6k only 160 rows total → micro target likely needs new short-window extraction from existing raw and still may shortfall; extension tags need evidence annotation/de-scope, not new raw.
- **Next order:** rubric v1.13 + B44 + role gate → targeted fill from existing raw (mega/B44/zero-natural targets) → evidence annotation including extension subtags → reannotation/re-curation → manual audit → final build; record all residual shortfalls. No API/GPU/server/training. Docs: gap register, plan, ledger, README, Obsidian; full suite **704 passed, 1 skipped**.

---
## v5.2 report-style language primary expansion — 91 rows / 92,916 tokens (2026-12-30, #151/#112)

**Why:** developer prioritised dataset quality over volume and authorised Opus 5.5 only after primary models are exhausted; primary report-style expansion was the next step after the 30-row pilot.

**What was done:**
- Expanded the pilot to **91 rows / 92,916 tool-free tokens** in `data/analysis/audit_2026-12-28/v5_2/language_support_report_style_round1/` (selected sha256 `e94ecd5bce799b7dd454ae9c60627d0b5cd46cb22f3efaff89482fa6ea524fa0`; manifest sha256 `e9efa04dae9ac9e06f973cac4a61ea3f44c7d4bdd7afb15e5ec0483333370f41`). Pilot 30 + expansion 61 (60 auto-curated completion reports + 1 creative deliverable); Opus 5.6 56 rows / 53,146 tokens, Fable 5.2 35 / 39,770; 76 English / 15 Thai; Fable build 35, Opus frontend 39, Opus SWE 8, Opus creative 9; token min/median/max 442 / 945 / 2,161.
- Auto-curated completion rows used factual notes extracted from the source report and gates: report ≥700 chars, ≥4 facts, ≥3 evidence facts, ≥1 strong evidence fact, all fact numbers present in source, English word-grounding ≥0.65, no malformed/placeholder fragments. Targets remain original final reports unchanged; no original build prompt + completion report pairing.
- Primary report-style benchmark report pool (145 classes from 178 candidates) is now processed: 91 included; 54 benchmark-class candidates excluded (prompt overlap 14, final-report overlap 10, unsafe/meta 20, <700 chars 1, no strong evidence 3, <4 facts 6); 33 non-benchmark classes excluded. No primary normalized benchmark final report remains unprocessed.
- QA passed: 91 unique prompts; 0 overlap with round-1 language or cleansed behavior selection; `tools: []`, off, zero tool calls; targets unchanged; numeric/word grounding passed; 0 CJK/control/private URL/personal secret; 9 public-URL rows; 75 redacted-placeholder rows recorded.
- Language/support total now **591 rows / 263,390 tokens = 1.89%** of the current 13.70M behavior base. Remaining primary general reserve 963 rows / 197,795 tokens (all → 1,554 rows / 461,185 tokens = 3.26%, still <0.5M; reserve is short, median 130 tokens, so not bulk-added). Gemini 4 Antigravity 164 screened /112,635 tokens require manual review. **Opus 5.5 not used:** authorized only after primary exhaustion; clean English final-report supply is thin (17 reports ≥500 chars; ~10–22k tokens; 97 short; Thai disallowed).
- Docs: new report `docs/reports/2026-12-30-v5.2-report-style-language-round1.md`; updated pilot pointer, language report, plan, ledger, README and Obsidian memory. No API/GPU/server/training; full suite **704 passed, 1 skipped**.

**Next:** quality-gated selection from primary prose reserve and/or a new Gemini 4 Chat Web report/technical prose wave for the quality-preserving route to 0.5–0.7M; Opus 5.5 English only as a thin fallback after primary is genuinely exhausted; continue §4.5 rubric v1.13/B44.

---
## v5.2 report-style language pilot — 30 Opus 5.6/Fable 5.2 final reports (2026-12-30, #151/#112)

**Why:** developer clarified that the language/support slice is for language and frontier-style report writing, does not need tool calls, and asked to use Opus 5.6 / Fable 5.2 benchmark final task reports — starting with a 20–30 row pilot before expanding.

**What was done:**
- Extracted 178 final-report candidates from normalized Opus 5.6 (128) + Fable 5.2 (50) tool sessions with text-only final reports; classified 145 as benchmark-report classes (Fable build 48, Opus frontend 63, Opus SWE 16, Opus creative 18) and excluded 33 reasoning-answer/short/meta/internal rows.
- Built pilot **30 rows / 33,010 tokens** in `data/analysis/audit_2026-12-28/v5_2/language_support_report_style_pilot/` (selected sha256 `6bcbffe27da0f1e8aeb546cfd4df3ae4c2ebd1994621d3509f5883c724133666`; manifest sha256 `4ae6c8efd91f8a666bc1f76f20adf4f3cfe81e4f0da50d9ad80a2f0a3b5bfeb3`). Composition: Opus 5.6 20 rows / 20,394 tokens; Fable 5.2 10 / 12,616; 25 English / 5 Thai; report kinds: Fable benchmark build 10, Opus frontend 8, Opus SWE 4, Opus creative deliverable 8.
- Method: **completion reports (22)** use a reporting-task prompt with curated verified notes + original final report unchanged; **creative deliverables (8)** use the original self-contained creative prompt + original deliverable. Explicitly avoided pairing the original build prompt with a completion report (tools removed) to prevent teaching fake completion.
- QA: 30 unique prompts; 0 overlap with round-1 language slice or cleansed behavior selection; `tools: []`, `reasoning_effort: off`, zero tool calls; assistant targets unchanged; all fact numbers grounded in source reports and English fact word-grounding ≥0.60; 0 CJK/control/personal-secret/private-URL; 6 public-URL rows and 20 redacted-placeholder rows recorded. QA sheet under gitignored `data/analysis/audit_2026-12-28/v5_2/language_support_work/report_style_pilot_qa.md`.
- Docs: new report `docs/reports/2026-12-30-v5.2-report-style-language-pilot.md`; updated language report, plan, ledger, README and Obsidian memory. Language/support now **530 rows / 203,484 tokens** (1.46% of current behavior base); token target 0.5–0.7M remains open; expansion to remaining ~115 eligible candidates is next. No API/GPU/server/training; data artifacts gitignored.

**Next:** review pilot prompts/QA; expand the same method to remaining eligible benchmark final reports; filter overlaps/private URLs/CJK/short rows; combine with round 1 and re-measure token share; continue §4.5 rubric v1.13/B44.

---
## v5.2 language/support round 1 — 500-row slice + raw supply survey + target decision (2026-12-30, #151/#112/#119)

**Why:** developer asked when Gemini 4 language data would fill the empty language/support slice, confirmed the teacher set (Fable 5.2 + Opus 5.6 + Gemini 4), and authorised targeted fill plus other-model fallback (e.g. Opus 5.5) if supply was short.

**What was done:**
- Surveyed raw/normalized/generated prose: `~/.claude/projects` 1,252 files (~5.65 GB); existing v5 language/trivial **1,212 rows / 295,515 tool-free tokens** (legacy metadata 491,153 included 195,638 tokens of tool schemas on 152 rows); new Gemini 4 collector **247 rows / 67,277 tokens** (v1 239 + v2 8 new); Opus 5.6 pure tool-free prose **11 sessions / 11,926 tokens** (7 prompts already in behavior selection → excluded; 4 selected / 5,477); Opus 5.6 trivial 111 / 27,615; Fable 5.2 **0 usable** (0 pure sessions; raw text-only mostly tool-session status); Opus 5.5 English fallback **0 clean self-contained direct pairs** (Thai disallowed); Gemini 4 Antigravity 215 Thai direct pairs (164 regex-screened / 112,635 tokens) reserve-only, context/safety review needed.
- Built deterministic round-1 slice: **500 rows / 170,474 tokens** (`language` 350 / 130,474; `trivial` 150 / 40,000; Thai 200 / English 300; Gemini 4 385 rows / 137,382 tokens; Opus 5.6 115 / 33,092; Fable 5.2 0; Opus 5.5 0). All rows `tools: []`, `reasoning_effort: off`, zero tool calls, unique prompts; 500/500 encode back to 170,474 tokens; 0 CJK/control/URL/placeholder/personal-secret hits; 0 prompt overlap with behavior selection. Selected sha256 `09c1f31f139e5dee0e88d2cc1ce6f9f7c0b1124c5aa4a4cbcb6c40ab9bfa8d96`; manifest sha256 `e642a8d1032c8aafb4773a21e50857a6a5ade65bd22b269e7577bfcb911cb30f`; artifacts under gitignored `data/analysis/audit_2026-12-28/v5_2/language_support_round1/`.
- **Target decision:** rows met (500), tokens **not** met (170,474 vs 0.5–0.7M; 1.23% of current 13.70M behavior base; 329,526 short of lower bound). Full clean primary supply is only 1,463 rows / 368,269 tokens (2.62%); hitting 0.5M needs looser rows or longer approved prose. No padding with tool-session reports/context-bound Q&A.
- **Audit finding:** 7 Opus 5.6 tool-free creative-prose rows already sit in cleansed behavior selection as `slice=reasoning` (B32/B33); excluded from language, flagged for rubric v1.13 re-triage.
- **Clarification (Fable Benchmark):** Fable 5.2 is **not** excluded from v5.2 — the cleansed behavior selection keeps **59 Fable 5.2 rows / 1,240,890 tokens / 34 sessions** (mostly f01–f52). The 0 applies only to tool-free language/support; its 50 tool-session final reports (41,324 tokens with prompts) are not tool-free prose and would need an explicit exception.
- Docs: new report `docs/reports/2026-12-30-v5.2-language-support-slice.md`; plan update (teacher policy + language round-1 deviation); ledger; Obsidian memory; issue #151. Sonnet 5.5 recorded as approved **supplemental behavior fill-only** Claude teacher (not language); worker/brief lane remains proposed pending confirmation. Merged via PR [#152](https://github.com/Slow-Inc/MinosFT/pull/152) (merge `0435406`). No code/data/API/GPU/server/training change in tracked files; full suite **704 passed, 1 skipped**.

**Next:** developer decision on token target (accept 500-row/170k shortfall, expand rows, generate longer approved prose, or review Antigravity reserve); re-triage 7 prose rows; continue §4.5 rubric v1.13/B44 + role gate + reannotation/re-curation before server/training.

---
## v5.2 selection readiness audit — B1–B44 alignment and gap register (2026-12-30, #112/#119/#141)

**Why:** developer asked how ready the selected raw data is to enter the pipeline and whether it aligns with the 40+ behavior headings.

**What was done:**
- Read-only audit of the cleansed round1 selection (**563 rows / 13,698,069 tokens**) against rubric v1.12 (B1–B43 + 65 extension tags), planned B44, plan §2–§4 composition/model/role rules, and the pipeline gates. Report: `docs/reports/2026-12-30-v5.2-selection-readiness-audit.md`; reproducible audit script/JSON under gitignored `data/analysis/audit_2026-12-28/v5_2/`.
- Formal gates pass: strict `curate_v5_2.py --require-rubric` exit 0, floors `{}`, quotas 77.24% SWE / 22.76% Taste, URL/control gates clean, 4,392-turn queue with blindness 4,392/4,392 passed and ~$13.22 Stage 1 estimate.
- Gaps found: **B44 = 0** and no rubric v1.13/role gate; **52 Sonnet 5.5 rows / 1,018,716 tokens / 26 sessions** outside the declared Opus 5.6 / Fable 5.2 / Opus 5.5 teacher set; **93 SubagentHandback worker rows** retained + **66 brief/worker-style prompt rows** (20 overlap) needing role classification; natural-primary replay showed **61/563 primaries are coverage-first reassignments**, **17/43 targets have zero natural primaries**, **5 targets have benchmark-only primaries** (B1/B4/B22/B25/B43); **50/65 extension tags are zero**; B32 is tagged on 563/563 rows (mean 15.3 tags/example); composition is short of plan targets (**563 vs 1,300–1,600 rows**, 0 language/support rows, 38 rows ≤6k tokens vs 240–300 micro-arc target, 7 mega-min shortfalls, Strata 21 vs 30–40, OrionFX 7 vs 20).
- Readiness verdict: **ready for the next CPU steps (reannotation/re-curation/rebalance); NOT ready to open the Stage 1 API server, Stage 2 GPU or training, and not ready to serve as the final v5.2 dataset.** Remaining blockers include §4.5 B44/rubric v1.13, role gate, manual audit sample, queue dedupe vs prior queues, held-out/leakage audit, final clean `03` build + `check_dataset --forbid-empty-thinking`, and explicit server approval.
- No code/data change by this audit; docs-only commit. Full suite **704 passed, 1 skipped** (Git Bash).

**Next:** developer decisions on (1) Sonnet 5.5 allowlist keep/remove, (2) worker/brief lane policy, (3) whether 563 is interim or must meet plan totals; then rubric v1.13/B44 + role gate + reannotation/re-curation + manual audit + composition fill + queue dedupe + budget/server approval.

---
## v5.2 raw cleansing follow-up: all URL schemes, truncated fragments, tracked URL gate (2026-12-30, #148/#141)

**Why:** after PR #147 merged, the developer asked to follow `/t4-dev-workflow` and merge. Review found the scheme guard only covered `http`/`https`/`htt`, truncated legacy URL fragments and two notice punctuation variants were still missed, and round1 cleansed artifacts needed regeneration plus a durable fail-closed check.

**What was done:**
- Created bilingual issue [#148](https://github.com/Slow-Inc/MinosFT/issues/148) (`bug`, `data-pipeline`, `Major`, `ready-for-agent`; native sub-issue of PRD #112) with the change-site survey and acceptance criteria.
- `scripts/02_redact_normalize.py`: replaced scheme-name lookbehinds with a token-boundary drive guard so every standard multi-letter URL scheme (`http`, `https`, `ssh`, `git`, `ftp`, `file`, uppercase) survives; `_PATH_TAIL` now stops before an escaped `\r`/`\n`/`\t` followed by a drive-letter colon so two drive paths separated by lone escapes are both masked while `\test`/`\etc`/`\new` folders remain one path; `C://Github` still masks.
- `scripts/03_filter_rebalance.py`: `BROKEN_URL_FRAGMENT_RE` (one shared `gates.py` vocabulary imported by `03`) repairs `http<REPO>`, partial placeholders (`htt`/`ttp`/`tp`/`p` + `<REPO>`) and legacy/full or truncated root fragments (`httpD:/projects.com`, `tpD:/projects.com`, `ttpC:/work.com`, …) before placeholder substitution; `HARNESS_CONTROL_NOTICE_RE` covers `Something went wrong while you were working.` prefix and `[Earlier usage-limit notes no longer apply` with `.` or `;`.
- `scripts/v5_distill/gates.py` + `curate_v5_2.py` + `train/check_dataset.py`: added `BROKEN_URL_FRAGMENT_RE` / `broken_url_fragments`, a fail-closed `malformed_url_selected` gate in curation (manifest records it) and a pre-training assertion in `check_dataset`; tests in `tests/test_check_dataset.py`, `tests/test_v5_2_curation.py`, `tests/test_redact_normalize.py`, `tests/test_filter_rebalance.py`.
- Re-cleansed round1 artifacts: `pool_cleaned.jsonl` (1,297 rows / 5,721 fragments repaired), annotations (48 URL spans), curated 563 rows / 13,698,069 tokens / Taste 22.76%, queue 4,392 turns / blindness 4,392/4,392. Tracked gate: baseline selected 204 rows / 789 fragments → cleansed selection and pool **0**; normalized unchanged at 392 rows / 7,134 fragments (7,133 `http<REPO>` + 1 `ttp<REPO>`; 03 repairs both at build time).
- T4 workflow: TDD red→green (8 failing tests before the fix); `/simplify` pass folded duplicate scheme/notice tests into parametrized tests and consolidated URL repair/validation into `gates.BROKEN_URL_FRAGMENT_RE` + `REPO_PATH_ROOTS` with no new abstraction/dependency; `/code-review` Standards + Spec subagents found no hard violations and their actionable findings were fixed (mid-history notice tests, tracked partial-scheme validation, tracked root repair, duplicate test folding, `C://` compatibility); `/scrutinize` and `/security-review` completed; T4 gates recorded in the commit/PR. Full suite: **704 passed, 1 skipped** (Git Bash).
- Docs: `docs/reports/2026-12-30-v5.2-raw-cleansing.md` refreshed with follow-up details and final hashes; issue #141 acceptance checklist updated/closed with evidence; baseline artifacts untouched.

**Validation:** full suite **704 passed, 1 skipped**; strict `curate_v5_2.py --require-rubric` exit 0 with `candidate_count=4102`, `selected_count=563`, `malformed_url_selected=0`, annotations 1,628 checked / 563 kept / 1,065 rejected, floors `{}`, 42/43 targets ≥3 primary (B28=2); queue 4,392 turns / 0 unresolved; CPU blindness **4,392/4,392 passed, 0 blocked**; tracked `broken_url_fragments` scan of cleansed selection/pool returns 0; no API/GPU/server/training.

**Next:** the §4.5 B44/rubric v1.13 pre-server gate remains open (rubric v1.13/audit addendum, role gate/label policy, reannotation/re-curation incl. replacement candidates for the 37 cut control-anchor rows, manual audit sample, held-out fixtures/leakage audit, explicit server approval). One unselected pool row has a pre-existing `(?P<repo>` placeholder-collision observation recorded in the ledger for follow-up.

---
## v5.2 raw cleansing: URL redaction + harness control notices fixed; round1 selection/queue cleansed (2026-12-30, #141)

**Why:** developer asked to audit raw data after Gemini found a URL-redaction bug and usage-limit notice anchors; follow-up direction was to focus on behavior, not harness-specific tool names (do not gate/drop rows because one target harness lacks a tool).

**What was done:**
- Source fixes with tests: `02_redact_normalize.py` no longer masks `https://github...` as a drive path; `03_filter_rebalance.py` adds reset/auto-continue/stop-hook/token-limit patterns to `NOTICE_RE`, strips harness control messages from example history via `HARNESS_CONTROL_NOTICE_RE`, and repairs legacy `http<REPO>` URLs in `_pseudonyms`. Full suite **667 passed, 1 skipped**.
- Cleansed round1 into new paths (baseline untouched): **600 → 563 rows**, **14,687,783 → 13,698,069 tokens**; 409 real + 154 benchmark; SWE 77.24% / Taste 22.76%. **37 harness control-anchor rows cut** (989,714 tokens: reset/something-wrong 11, Stop-hook state 24, token-limit resume 2); 4 rows kept with notices stripped in place (152, 521, 522, 567); URL corruption repaired in **204 selected rows (34 train=True)** without cutting them; pool 1,297 URL rows / 5,718 URL strings and 220 control-message rows / 338 messages cleaned; annotations 48 URL spans repaired, 192 spans reindexed, 26 notice-derived task spans corrected, 4 primaries rebalanced; coverage floors {}, 42/43 targets ≥3 primary (B28=2); extension tags B5.ci 69 / B10.deps 95 / B38.external_docs 149 (floors met); `mega_min_ok=false` shortfall 7.
- Behavior-first harness policy applied: **93 worker `SubagentHandback` rows retained and labelled worker lane** (81 train rows / 86 train calls; 2,312,047 tokens; 69 sessions) via `worker_handback_lane.json`, **not B44 main**; main-agent delegation rows remain 0. **`AskUserQuestion` retained as B28 behavior** (4 train rows / 7 train calls; 17 rows / 22 calls overall). No strict single-harness tool-catalog gate added. Retained context anchors observed: Chrome tool doc 6 rows / 160,247 tokens, Workflow authoring reference 3 / 92,573, AFK goal resume 8 / 129,374 (flagged for rubric v1.13).
- Rebuilt cleansed Stage 1 queue for **284 zero-think rows** (104 sessions; 7,345,887 tokens): **4,392 turns**, 384 turns with images, 0 unresolved; CPU blindness **4,392/4,392 passed, 0 blocked** (6 workers); estimated Stage 1 cost **~$13.22**. Legacy `full_normalized_v8_2.jsonl` was left unchanged (392 rows / 7,133 `http<REPO>` placeholders remain; 03 repairs at build time and computes session IDs before pseudonym repair; 02 fixed for future rebuilds).
- Plan §2.12/§4.5 updated with the harness/tool behavior policy; report at `docs/reports/2026-12-30-v5.2-raw-cleansing.md`; cleansed artifacts under `data/analysis/audit_2026-12-28/v5_2/rubric_selected_round1_cleansed/`, `annotations_round1_cleaned.jsonl`, `annotation_summary_cleaned.json`, `data/interim/guided_thinking_v5/v5_2/pool_cleaned.jsonl`, `data/interim/guided_thinking_v5/v5_2_selected_round1_cleansed/` (gitignored data).

**Validation:** full pytest **667 passed, 1 skipped**; strict `curate_v5_2.py --require-rubric` exit 0 (`annotations_checked=1628`, kept 563, rejected 1,065, missing 0, ignored 0, all hard gates clean); queue mapping 4,392 turns, 0 unresolved; CPU parallel blindness 4,392/4,392 pass, 0 blocked; `git diff --check` clean. No API, GPU, server, training or `.env` access.

**Next:** §4.5 B44/rubric v1.13 gate remains open — audit addendum, role gate/worker-lane policy, reannotation/re-curation with replacement candidates for the 37 cut control-anchor rows (mostly B30/B21), manual audit sample, held-out fixtures/leakage audit, then explicit server approval.

---
## v5.2 plan adds B44 Subagent usage + pre-server gate (2026-12-30, #141/#121)

**Why:** developer directed adding subagent usage to the plan, with a Subagent section before opening the server; the overlap check also found worker-only SubagentHandback rows and no main-agent delegation in selected round1.

**What was done:**
- Updated `docs/superpowers/plans/2026-12-29-v5.2-behavioral-sft-plan.md`: added **B44 Subagent usage & delegation** (target row + §2.12), a **§4.5 Subagent usage lane — pre-server gate**, and updated §2.3/§2.5/§4.2/§4.4/§6.2/DoD for B44/worker-handback routing. Main-agent delegation/brief/handback-verification/integration is now in scope; worker-only `SubagentHandback` rows remain worker lane and are not B44 main positives.
- Recorded the current gap: round1 (v1.12) selected 600 has **0 Agent/SendMessage/Workflow calls** and **93 rows / 69 sessions / 2.31M tokens** worker-only `SubagentHandback`; no B44 main-agent examples yet. Plan §4.5 requires rubric v1.13/audit addendum + role gate + reannotation/re-curation + queue/CPU checks before any Stage 1 API / Stage 2 GPU server opens.
- No rubric code, annotations, selection, queues or pipeline behavior changed; no API/GPU/server/training called.

**Validation:** docs-only; full suite 656 passed, 1 skipped; `git diff --check` clean; plan headings order §2.12 Subagent → §4.5 Subagent pre-server gate → Phase 3 → §4.5 server-gate reference.

**Next:** implement the §4.5 gate (rubric v1.13/B44 + role classifier + SubagentHandback exclusion + reannotation/re-curation + B44 selection/queue/CPU verify) before opening the server.

---
## v5.2 raw selection round 1 — 600 selected, Stage 1 queue ready (2026-12-30, #141/#119)

**Why:** developer asked to run the raw selection end-to-end through the step where a server must be opened.

**What was done:**
- Filled all **1,628** worksheet rows with evidence-based annotations (`annotations_round1.jsonl`; sha256 `481e0d022a441526339f1cd7623bd69ff80909026b8663888a4923bcf7b32e6c`); strict `curate_v5_2.py --annotations ... --require-rubric` passed and selected **600 examples / 14,687,783 tokens**: 446 real-project + 154 benchmark; 479 SWE / 11,569,658 tokens (78.77%) and 121 Taste / 3,118,125 tokens (21.23%); 100% Claude sources (Opus 5.5 297, Opus 5.6 188, Fable 5.2 61, Sonnet 5.5 54).
- Rejected 1,028 worksheet rows: benchmark taste outside quota subset 369; cap-dropped 317; review-only triage 227; selected read-only review tasks 114; one non-Claude `antigravity`/Gemini row that leaked into the candidate preview 1. No review micro-arcs were kept.
- Coverage: zero floor shortfalls; all B1–B43 parents covered; 42 have >=3 primary examples (B28 has 2); extension floors met (B5.ci 94, B10.deps 98, B38.external_docs 149); 2,938 evidence spans validated against selected messages; benchmark route and strict gates clean.
- Built the selected-only Stage 1 queue for **295 zero-think rows** (104 sessions; 7,666,538 tokens): **4,554 train-assistant turns** mapped to exact normalized `(session_line, msg_index)` (4,526 by tool-call IDs; 24 exact content; 3 unique in range; 1 similarity; 0 unresolved); `queue.jsonl` sha256 `00b67c15bf4f9cb8b74a0f5b9b1b514e4b8de077826d698f02d8a9cced791426`; 415 turns include images; estimated Stage 1 cost **~$13.71** at prior measured $0.00301/turn (median-rate ~$12.98), above the earlier ~$6–10 envelope.
- CPU-only `verify_blindness_on_queue` run on 100% of queue turns: **4,554/4,554 passed, 0 blocked** (0 API calls); result recorded in `queue_manifest.json` / `blindness_verify.json`. No API, GPU, server, training or `.env` access.
- Report: `docs/reports/2026-12-30-v5.2-selection-round1.md`; artifacts under `data/analysis/audit_2026-12-28/v5_2/rubric_selected_round1/` and `data/interim/guided_thinking_v5/v5_2_selected_round1/` (all gitignored data).

**Validation:** strict curate exit 0; `rubric.mode=annotated`, `enforced=true`, annotations 1,628 checked / 600 selected / 1,028 rejected, missing 0; empty-thinking / over-limit / duplicate / orchestration gates 0; quota 78.77/21.23; coverage shortfalls {}; all selected metadata has behavior tags/primary/reason/evidence. Docs-only record commit; no code/config change.

**Caveats:** annotation tags are evidence-rule-generated, not a manual row-by-row review; the plan's manual audit sample (30–50 thinking turns + 10 mega windows + 5 images) and tag-precision review remain required before final dataset/training. One non-Claude preview row suggests a follow-up source gate in preview/curation. Stage 1 cost estimate exceeds the earlier envelope; developer budget approval is required.

**Next (superseded by the B44 pre-server gate above):** open/authorize the teacher API (Stage 1, `--stage1-only`) for the 4,554-turn queue; then export Stage 2 batch and open the GPU host; apply accepted rewrites, re-run `03`/curate, complete manual audit + held-out/leakage checks, and final `check_dataset --forbid-empty-thinking`.

---
## Selection-ready clean candidate pool + annotation worksheet (2026-12-30, #141/#119)

**Why:** developer asked to make the pipeline ready to start selecting raw data after freeing D: space.

**What was done:**
- Added `curate_v5_2.py --annotation-template PATH` (commit `624f25c`): blank JSONL worksheet for every eligible candidate after deterministic gates, including review-only-triage and cap-dropped rows; template rows include `reject_reason`; review-only triage is decided after deterministic gates and message dedup is recorded only after that gate. Tests cover template rows, dedup regression, keep/reject completion and cap-dropped rows.
- Clean-commit full build from `624f25c`: 8 byte-balanced single-worker `03` chunks, all exit 0, `code_dirty=false`, config sha `f3746b77...`, rubric v1.12/document sha `dcd5929b...`; merged pool 4,102 examples / 102,740,486 tokens / 521 image examples, sha256 `c499cc67...`; chunk manifests + `build_provenance.json` under `data/analysis/audit_2026-12-28/v5_2/clean_candidate_build/`.
- Clean candidate curation: 4,102 → 1,084 selected (523 benchmark, 561 real; 5 mega-min shortfalls; pre-annotation quota 55.99/44.01); annotation template 1,628 rows (1,084 selected + 317 cap-dropped + 227 review-only; 532 benchmark); template sha `f62e548c...`; manifest sha `3f83b548...`; curated sha `84ed15d5...`; paths `data/interim/guided_thinking_v5/v5_2/{pool.jsonl,annotation_template.jsonl}` and `data/analysis/.../full_candidate_curation/`.
- Docs: updated plan §4.2, pipeline report, ledger, DONE.

**Validation:** full suite 656 passed, 1 skipped (Git Bash); chunk manifests all clean commit/config/rubric; template is a superset of all 1,084 selected pool_index values and required keys/`keep=null` verified; Standards+Spec review of template export fixed dedup/reject_reason/tests; no Stage 1/2, GPU, training or new raw collection.

**Next:** fill the 1,628-row worksheet coverage-first, run `curate_v5_2.py --annotations ... --require-rubric` (all eligible candidates must be annotated), rebalance quota, manual audit, Stage 1/2 approval, held-out fixtures/leakage audit, clean final build/`check_dataset`.

---

## Candidate artifacts relocated after D: disk cleanup (2026-12-30, #141/#119)

**Why:** developer freed D: disk space after the candidate run; the full pool/curated files had originally been staged under `%TEMP%` because D: had only ~0.19 GB free.

**What was done:** relocated the full candidate pool to `data/interim/guided_thinking_v5/v5_2/pool.jsonl` and the curated file + manifest to `data/analysis/audit_2026-12-28/v5_2/full_candidate_curation/`; updated the pipeline report and open-work ledger to the new paths/free-space state.

**Validation:** D: free 7.71 GB; pool sha256 `c499cc67414f196eb1d82f976f901813a0218c2daff18668c303380c41895d1e` matches manifest provenance; curated line count 1,084 matches manifest `selected_count`; docs-only + data move, no code/test changes.

---


## v5.2 raw-selection pipeline aligned with rubric v1.12 (2026-12-30, #141/#119)

**Why:** developer asked to start and align the whole v5.2 raw-selection pipeline with the plan's raw-selection requirements after the readiness review found stale benchmark policy artifacts, no rubric behavior-tag/annotation layer, stale previews, and pending Stage 1/2.

**What was done:**
- Added `scripts/v5_distill/rubric_v1_12.py`: frozen `coder-behavior-rubric-v1.12-2026-12-30` constants, `B1`–`B43` + 65 extension tags, coverage floors, tag/primary validation, benchmark/review-only route checks and rubric document fingerprint.
- `scripts/v5_distill/curate_v5_2.py`: preview path preserved; added `--annotations`, `--require-rubric`, `--rubric`; annotated selection writes per-example `behavior_tags`/`primary_behavior`/`review_only`/`rubric_version`, manifest rubric document sha256, coverage by tag/parent/primary, floor shortfalls, quota summary, `rubric_rejections` and route/rejection counts; missing/invalid/duplicate annotations fail closed.
- `scripts/03_filter_rebalance.py`: `--rubric-version` recorded in build manifest plus `rubric_versions_selected` and `behavior_tags_missing_selected`.
- Added `tests/test_v5_2_raw_selection_rubric.py` and 03 manifest/version tests; red→green. Full suite **652 passed, 1 skipped** (Git Bash); `git diff --check` clean; config sha unchanged.
- Refreshed gitignored `benchmark_audit.json` and `source_list.json` to the 2026-12-29 policy (benchmark logs are training data when tagged; held-out = new external suites); noted the zero-think probe ran under the old exclusion policy and must be reassessed.
- Full candidate run: 1,211-session `v8_2` input built as 8 byte-balanced single-worker chunks (all exit 0) → **4,102 unique pool examples**, **102,740,486 tokens**, **521 image examples**; unannotated candidate curation **4,102 → 1,084 selected**, including **523 benchmark-tagged** and **561 real-project**. Candidate quota is 55.99% `swe_behavior` / 44.01% `taste_frontend_3d` tokens (pre-annotation, not final); 5 mega-min supply shortfalls; **1,084/1,084 selected still lack behavior tags** pending manual annotations.
- Candidate manifest copy: `data/analysis/audit_2026-12-28/v5_2/full_candidate_curation/curation.json`. At ship time D: had only ~0.19 GB free; full pool/curated were initially staged under `%TEMP%\minosft-v5_2_chunks` and were relocated after disk cleanup (see entry above).
- Updated v5.2 plan §4.1/§4.2 interfaces, README status, and added `docs/reports/2026-12-30-v5.2-raw-selection-pipeline.md`.
- Review fixes (Standards + Spec): removed personal temp paths; validate annotation semantics upfront (fail closed even on gated-out candidates), reject non-integer/duplicate/unknown `pool_index`; `--require-rubric` now requires an annotation for every eligible candidate (partial files fail closed); annotated review-only triage rows reach labelled `B37.review`/checks micro-arcs; benchmark route gate covers B30/B35/B39 and bans B21.compact/B40.resource/B41.verify_ops; `03` validates known/consistent rubric versions, records rubric document/hash and `--require-rubric-metadata` enforces behavior_tags + per-example version; malformed annotation JSON caught; external rubric path stored as filename; shared 03 test helper; full tag-catalog parity test against audit §4. Scrutinize fixes: kept curated examples carry `keep_reason`/`evidence_spans` in metadata; manifest records pool/input/config/annotation provenance hashes; strict `--require-rubric` fails on unannotated review-only triage candidates; `03 --require-rubric-metadata` validates tags/primary/reason/evidence/version and records rubric document/hash.

**Validation:** CPU-only; full suite 652 passed, 1 skipped; 03 chunk runs all exit 0; candidate curation gates 0 empty-thinking/over-32,768/duplicate/orchestration; config sha `f3746b77...`; no Stage 1/2, GPU, training, or new raw collection.

**Known limits:** candidate set is unannotated and not final; final selection still needs coverage-first manual annotations, quota rebalance (benchmark/taste share), manual audit sample, Stage 1/2 for selected zero-think turns (developer approval), held-out fixtures/leakage audit, disk cleanup, and a clean-commit/config final build with `--rubric-version` and `check_dataset --forbid-empty-thinking`.

---

## Behavior guardrail extensions after Claude-first check — rubric v1.12 (2026-12-30, #112/#119)

**Why:** developer proposed four additional behavior guardrails and asked to check whether Claude already has them before adding: (1) stop-loss/anti-thrashing after 2–3 failed hypotheses or permission/environment/ambiguity blocks; (2) anti-reward-hacking (no test weakening/skip/xfail/fake green) and minimal diff (no incidental format/rename/refactor); (3) workspace hygiene (final `git status`/`git diff`, remove debug logs/temp scripts/screenshots/scratch); (4) evidence-based pushback when a user premise is wrong (verify first, correct briefly with `file:line`, no sycophancy).

**What was done:**
- Added `docs/research/2026-12-30-claude-behavior-extension-evidence.md`: read-only scan of 899 target Claude sessions (Opus 5.5 514, Opus 5.6 329, Fable 5.2 56) in `full_normalized_v8_guided.jsonl` + existing audits, with per-behavior examples and coverage limits.
- Coverage decision: Claude evidence is partial-to-strong for all four but uneven. Workspace hygiene is covered by existing `B22.clean` (+ `B36`/`B14`/`B40`), so expanded `B22.clean`; no duplicate `B36.hygiene`. Added extension tags under existing B targets: `B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback`; no new B number (B1–B43 unchanged).
- Audit report: Addendum 12, §2.12, extension rows, gate 18, revision history; rubric `coder-behavior-rubric-v1.12-2026-12-30` (v1.12 supersedes v1.11; v1.0–v1.11 never used).
- v5.2 plan: §2.11, extension clauses, H10, behavior guardrail fixtures, DoD gate. Canonical policy §1/§5/§7/§8.
- Synced README, PRODUCT (lang markers + full Thai mirror), UBIQUITOUS_LANGUAGE (glossary EN/TH + full Thai addendum), Obsidian Home/frontier-gaps, taxonomy, open-work ledger, expanded audit, v1.11 evidence-note supersession note, qwen4 efficient-behavior evidence pointer, DONE.
- Evidence/caveats: Claude examples include stop/ask after repeated permission/review caps (L1206/L1205/L1087), test integrity (L440/L1033/L1205), minimal diff (L441/L497/L1156/L1205), workspace cleanup (L1209/L989/L1033/L844; 510/899 final-20 `git status`/`git diff` matches), pushback (L1179). Exact 2–3-hypothesis threshold and test-weakening/incidental-edit/false-premise rates are unmeasured; L1179 is the only explicit multi-turn user-premise correction; baseline/eval TBD Phase 5.
- Review fixes: gave the v1.12 EN/TH governance addenda their own `lang` marker pairs, marked legacy v1.11 checklist entries superseded and annotated older English-only addenda; added `B17.stop_loss`/`B20.integrity`/`B24.minimal`/`B32.pushback` to the plan §4.2 harvest list, gate 17/18 pointer to §2.5 and the platform-skip exception to gate 18; made permission/environment/ambiguity blocks explicit for `B17.stop_loss`; corrected the L1209 repo label (Dynamic KVCache), L844 msg63 citation and tightened L1033/L1205/L1179 paraphrases; aligned the plan `4+` attempt-budget wording, B17 overlap list (`B28/B4`) and the `B32.pushback` observable vs B29, plus qwen4 evidence-pointer wording.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); 230 local Markdown links, 0 broken; plan 43 contiguous B rows; `git diff --check` clean.

**Known limits:** directional content+tool scan includes benchmarks/reviews and is not a rate estimate; no new raw collection/API/GPU/model tests; Claude evidence uneven and thin for user pushback; exact thresholds and rates unmeasured; held-out fixtures/metrics/baselines TBD Phase 5; no new target.

---

## Behavior-bottleneck benchmark evidence & source verification — rubric v1.11 (2026-12-30, #112/#119)

**Why:** developer asked to record the verified public benchmark profile and the conclusion that focusing v5.2 on behavior is correct because the available data shows behavior/long-horizon execution is the main bottleneck; also to preserve corrected provenance for LiveBench, GPQA, and the supplied reasoning table.

**What was done:**
- Added `docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md`: verified 2026-12-30 public profile (DeepSWE 61.8/NL2Repo 51.7; SWE-rebench 29.7% resolved, pass@3 49.0%, 29.9M tokens/problem; FrontierCode 16.1%; Terminal-Bench 21.2 vendor / 21.7 AA; LiveBench 2.0 Agentic 24.7, Coding 53.1, Reasoning 75.8, Research 77.5; AA xhigh 278k output tokens/task and 49.6 min/task; GPQA paper as Google-proof reasoning; AA MMMU-Pro 76.3; HF vision/3D/long-horizon claims) with source links and boundaries.
- Recorded behavior-first focus as the evidence-supported highest-leverage conclusion; kept the raw-capability/architecture ceiling, benchmark harness/effort heterogeneity, and held-out requirement explicit.
- Corrections: LiveBench Coding 77.8 not on official page (53.1); supplied AIME/Furniture Assembly/Physical Engineering's Last Exam/FrontierMath/CritPt/Mystery/Chess items unverified and excluded; GPQA 86.9 vendor-reported/public-2023; AA does not report GPQA/HumanEval; HumanEval 94.51 attribution disputed; AA headline is xhigh not default high.
- Added audit report §2.11 + gate 17; plan §2.10 + §6.4 H9 benchmark-profile diagnostic; canonical policy §1/§5/§7/§8; GPQA reclassified as a closed-book scientific-reasoning guardrail; fixed stale rubric references; updated README, PRODUCT, taxonomy, Obsidian Home/frontier-gaps, open-work ledger, expanded audit, glossary, references, Qwen4 architecture notes, Fable note.
- Revised rubric to **`coder-behavior-rubric-v1.11-2026-12-30`**: v1.11 supersedes v1.10; v1.0–v1.10 never used; no new target; B1–B43 unchanged.
- Review fixes: wrapped the new PRODUCT/UBIQUITOUS addendum with `lang` markers and full Thai mirrors; added glossary entries **Behavior-bottleneck benchmark profile** and **Benchmark-profile diagnostic**; corrected B41/B42 addendum-version labels; propagated GPQA attribution caveats to README/architecture notes/Fable note; added source/date/effort/harness provenance labels to the evidence note; localized the canonical v1.11 policy bullet to Thai; fixed remaining stale current-state rubric references.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); 204 local Markdown links, 0 broken; plan 43 contiguous B rows; `git diff --check` clean.

**Known limits:** public benchmark snapshot only; not a matched-harness/effort experiment; no new raw/API/GPU/model test; benchmark scores are not causal proof; hidden fixtures/evaluator/raw selection/build remain TBD Phase 5; unverified supplied figures remain excluded.

---

## Visual reference grounding & detail transfer — rubric v1.10 (2026-12-30, #112/#119)

**Why:** developer observed that Frontier 3D/creative outputs are rich in detail because weights contain fine detail, while Qwen4-35B often produces bare/basic shapes with almost no surface detail — it knows rough shape, not detail. Qwen4-35B already has strong pure reasoning beyond its size; letting it **actually see real references from search** should make 3D quality jump significantly.

**What was done:**
- Added **§2.10 Visual reference grounding & detail transfer policy (v1.10)** to audit report and **§2.9** to plan; added bullet to canonical policy §1 and all supporting docs.
- Extended B43 with 2 tags: `B43.visual_refs` (retrieve AND actually view/analyze real visual references — images/photos/assets/illustrations; image search/read_image/browser/contact sheets; extract concrete features; cite/license; no fabricated refs; adaptive scope), `B43.surface_detail` (use strong reasoning to transfer observed detail into voxel/3D geometry/material/ornament/surface texture/micro-detail/lighting/context under budget; compare render-vs-reference and iterate on flatness).
- Policy: search must include visual references (not text-only); actually view/analyze images; extract silhouette/proportion/ornament/surface/material/weathering/palette/lighting/context; transfer via reasoning; compare rendered screenshots to references and refine; cite/license; no fabricated refs; no search-only without construction; no-search frontier voxel logs remain plan/visual-verify only, not visual-research positives; hidden eval includes broad landmark/voxel briefs with/without visual references + detail-richness/render-vs-reference metrics; thin-supply 8–12 documented.
- Revised rubric to **`coder-behavior-rubric-v1.10-2026-12-30`**: v1.10 supersedes v1.9 before use (v1.0–v1.9 never used); gate 16 visual-reference grounding & detail transfer; B43 routing/evidence, hidden-test eval, DoD visual gate, revision history; no new target (B1–B43 unchanged).
- Updated audit report, plan, canonical policy, README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit, glossary.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links validated; plan 43 contiguous B rows; `git diff --check` clean; CI passed.

**Known limits:** policy/tags/gates update only (no new target); visual-reference retrieval/viewing + surface-detail transfer baselines and hidden fixtures/evaluator/raw selection/build remain TBD Phase 5; visual-reference research-positive supply thin (8–12 documented); no new raw/data/training changes.

---

## Creative search-depth & curation policy — rubric v1.9 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.10** with the visual-reference grounding/detail-transfer addendum; v1.9 was never used for selection.

**Why:** developer clarified that in creative/3D/voxel work, search is allowed and **should** be used: at Qwen4-35B's parameter scale, weights alone cannot supply enough comprehensive/creative detail; the model must extrapolate from the prompt how much/what to search, identify landmark/subject candidates, search fine form/detail + setting/context beyond weights, and curate coherent complementary iconic elements (rather than random clutter). Example: “make a Japanese landmark in voxel, as magnificent as possible” → landmark candidates/where they are; broad knowledge may be in weights but fine shape/detail/context is not; search detail + area/setting; then add coherent motifs (torii, lake, mountain, Japanese weather, temples, gassho-zukuri, ryokan/tea house, Japanese house, bonsai), not random clutter. This aligns with extrapolating from underspecified prompts.

**What was done:**
- Added **§2.9 Creative search-depth & curation policy (v1.9)** to audit report and **§2.8** to plan; added creative search-depth bullet to canonical policy §1 and supporting docs.
- Extended B43 with 4 tags: `B43.identify` (identify/select subject/landmark with rationale), `B43.scope` (adaptive search scope/budget from prompt; not none/endless), `B43.detail` (fine form/detail/proportion/material/color/architecture + setting/area/terrain/weather/context beyond weights), `B43.curate` (coherent complementary iconic elements/theme/palette/composition; avoid random clutter/overcrowding).
- Policy: layered knowledge (coarse weights may suffice but verify; fine detail/context search authoritative/visual/cultural references); identify→scope→detail→curate→implement→multi-angle verify; cite sources; no-search frontier voxel logs remain plan/visual-verify only, not research positives; hidden eval uses broad creative briefs (e.g., voxel Japanese landmark “most magnificent”) with search-depth/detail-fidelity/curation-coherence/3D-quality checks; compare with/without search; over/under-search metrics.
- Revised rubric to **`coder-behavior-rubric-v1.9-2026-12-30`**: v1.9 supersedes v1.8 before use (v1.0–v1.8 never used); gate 15 creative search-depth & curation; B43 routing/evidence, hidden-test eval, DoD creative gate, revision history; no new target (B1–B43 unchanged).
- Updated audit report, plan, canonical policy, README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit, glossary.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links validated; plan 43 contiguous B rows; `git diff --check` clean; CI passed.

**Known limits:** policy/tag/gates update only (no new target); search-depth/detail-fidelity/curation baselines and hidden fixtures/evaluator/raw selection/build remain TBD Phase 5; research-positive supply for creative detail/curation thin (8–12 documented); no new raw/data/training changes.

---

## Strategic direction: capability & discipline first, knowledge compensated by search — rubric v1.8 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.9** with the creative search-depth/curation addendum; v1.8 was never used for selection.

**Why:** developer clarified that coding work does not always require huge parameter counts; **raw capability + work discipline + high-efficiency workflow** are primary, while moderate knowledge suffices for core coding domains (algorithms, logic, software concepts) and out-of-weight knowledge is compensated by **search/retrieval**. v1.7's “limited active params ⇒ search” framing was corrected: search must not replace capability/discipline or become a crutch.

**What was done:**
- Added **Strategic direction (v1.8)** to audit report §2.8, plan §2.7, canonical policy §1, and all supporting docs; corrected v1.7 framing.
- Policy: keep behavior/workflow SFT focus B1–B43, no knowledge-injection/encyclopedic curriculum; rank/select by discipline/workflow + raw coding/algorithm/logic evidence over knowledge volume; knowledge guardrail (GPQA/reasoning) + held-out raw-capability (algorithm/logic/coding) + workflow efficiency eval; B38/B43 search-enabled knowledge-unknown eval + closed-book core-knowledge guardrail; reject search-as-crutch for weak coding/planning/verification, over-search on known/core tasks, under-search on unknown facts, fabricated sources, encyclopedic targets.
- Revised rubric to **`coder-behavior-rubric-v1.8-2026-12-30`**: v1.8 supersedes v1.7 before use (v1.0–v1.7 never used); gate 14 capability/discipline priority & knowledge placement; B43 direction rationale; plan/hidden-test fixtures/DoD direction gate; revision history. No new target: active range remains **B1–B43**.
- Updated audit report, plan, canonical policy, README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit, glossary; no new raw/API/GPU/model test.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links validated; plan 43 contiguous B rows; `git diff --check` clean; CI passed.

**Known limits:** strategy/policy clarification only (no new target); raw-capability/workflow/knowledge-guardrail baselines and hidden eval fixtures remain TBD Phase 5; research-positive supply thin; evaluator/raw selection/build not implemented; no new raw/data/training changes.

---

## Knowledge asymmetry & research compensation — rubric v1.7 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.8** with the strategic-direction clarification; v1.7 was never used for selection.

**Why:** developer clarified that the B43 research/unknown-queue component exists because Frontier has very large parameter counts and can sometimes answer without search, whereas **Qwen4-35B-A3B has limited active parameters (~3B)** and must compensate for ignorance with **real retrieved data** — web search and all other sources (repo docs/source/tests, official/package docs, reference images, local files, tool experiments, memory/handoff). We must not teach Qwen to imitate frontier “no-search” on unknown-dependent facts.

**What was done:**
- Added **§2.7 Knowledge asymmetry & research compensation policy (v1.7)** to the audit report, with rationale, observed-vs-target analysis and policy rules.
- Added **knowledge-asymmetry rule** to B43 and the B38/B43 research routing: no-search frontier voxel logs (L1098, f13/f14/f15/f45) are design/planning/visual-verification examples only, **not research/unknown-queue positives** for Qwen; research positives require actual research actions or verified citations (e.g., L1202 AETHER asset research, B38 docs-first 118/246 edited sessions and 37/756 external-research sessions); hidden eval includes knowledge-unknown tasks with search/tools; routine/known tasks stay direct (no over-search); no fabricated searches/sources; thin research-positive supply documented, never synthetic retrieval.
- Revised rubric to **`coder-behavior-rubric-v1.7-2026-12-30`**: v1.7 supersedes v1.6 before use (v1.0–v1.6 never used); added gate item 13, updated B43 routing/evidence, hidden-eval knowledge-unknown tasks, rejected list, and revision history.
- Updated plan (§2.6, §2.5, §3.2, §4.1, §5A, hidden-test fixtures, DoD knowledge-asymmetry gate), canonical policy (§1/§5/§7/§8), README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit and glossary.
- No new B target; active range remains B1–B43. Research-positive supply for B38/B43 is thinner than total supply; no new raw/API/GPU/model test.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links validated; plan 43 contiguous B rows; `git diff --check` clean; CI passed.

**Known limits:** knowledge-asymmetry policy is a rubric/gates update (no new target); research-positive windows must be curated from existing actual-research sessions; hidden knowledge-unknown eval fixtures/evaluator/raw selection/build still pending; no new raw/data/training changes.

---

## Cross-domain creative synthesis — B43 + rubric v1.6 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.7** with the knowledge-asymmetry/research-compensation policy; v1.6 never used for selection.

**Why:** developer described Frontier behavior on a broad creative brief (voxel Japanese garden with pagoda/dragon/trees/clouds/falling pink petals/villagers): deliberate design questions (scale/sky/trees/petal motion/layout/palette/villagers count/clothing), record unknowns for research instead of guessing (Japanese scenery/tropes/clothing), research → design plan → implement → verify; asked to check actual data and add to plan.

**Data inspected (existing `v8_guided`; no new raw):** exact prompt absent. Closest real: **L1098 Fable 5.2 `Voxel Pangoda 1`** (92 msgs; 200k-voxel pagoda garden/cherry blossoms; plans grid height 120/five-tier pagoda center 88,88/palette <255; Three.js vs hand-rolled WebGL2 tradeoff + pin three@0.170.0; splits modules + Node22 bounds/voxel check; 8 headless-Chrome screenshot args; final no console errors; **no WebSearch/WebFetch**). Fable 5.2 benchmark voxel tasks: **L1151 f13 Floating Voxel Lighthouse** (72 msgs; 5 screenshot args), **L1164 f15 Medieval Windmill & Canal Village** (64; 4), **L1166 f14 Cyberpunk Alley** (73; 6; verification table 0 console/shader errors, 190–280 fps, presets/interactions), **L1181 f45 3D Voxel Floating Tea House** (Thai/Japanese, 62; 4; no errors/warnings); all search 0. **L1202 AETHER** (Opus 5.6 Awwwards, 211 msgs): 41 pre-write design-keyword assistant msgs, Poly Haven CC0/Openverse asset research + lighting/material/composition tradeoffs. Interpretation: Frontier shows design/technical planning + visual verification; explicit unknown-queue/cultural research is partly the desired extension (best fit L1098/L1202/B38/B23); confidence medium; 8–12 thin-supply documented.

**What was done:**
- Added **B43 Cross-domain creative synthesis & research-backed design planning** + 5 tags (`B43.decompose`, `B43.unknowns`, `B43.research`, `B43.plan`, `B43.verify`) to plan (B1–B43), canonical policy §1/§5/§7/§8, README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit and glossary.
- B43 requires: decompose broad creative brief into design questions/dimensions; explicit unknown/research queue for absent/uncertain cultural/aesthetic/technical facts (no guessing); research authoritative/cultural/visual/technical references and synthesize constraints; design plan with alternatives/tradeoffs; implement; verify multi-angle visual (design intent) + console/shader errors + FPS/load + interaction/responsive + refinement; no plan/mood-board-only or cliché/copy/unbounded browsing.
- Revised rubric to **`coder-behavior-rubric-v1.6-2026-12-30`**: B43 creative/voxel/design benchmark + real design sessions task-matched; benchmark creative training only, never auth/DB/functional production proof; B43 8–12 thin-supply documented; hidden-test/eval and rejected-list updates.
- Updated plan §2.1/§2.5/§3.2/§3.4/§4.1/§4.4/Phase 4–5/§6/DoD and related docs; v1.0–v1.5 never used.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links and plan table validated; `git diff --check` clean; CI passed.

**Known limits:** B43 baseline TBD in Phase 5; evaluator/hidden-test fixtures/raw selection/build not implemented; exact prompt absent; explicit unknown-queue/cultural research is partly desired extension beyond observed voxel logs; B43 8–12 thin-supply; no new raw/data/training changes.

---

## Relation-aware targeted exploration — B42 + rubric v1.5 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.6** with the B43 cross-domain creative addendum; v1.5 was never used for selection.

**Why:** developer clarified the goal: model must extrapolate from broad prompts using existing Frontier raw data; survey thoroughly before editing but **targeted, not read every file** — map file relationships/connections, read relevant chains deeply, consider alternatives/tradeoffs, lower tokens/noise while staying accurate; consistent with searching when unknown. Added before any raw selection; rubric moved **v1.4 → v1.5** (v1.0–v1.4 never used).

**Evidence (composite, no new scan):** B2 Qwen first read/visual median 16 (target ≤7), 82 conjecture-dense edit-only steps (12.4%, 9/10; 56/82 after observation); B11 Qwen read+grep 3.0%, 97 pipe calls, Claude scoped 59–65%; B12 0/9 project config read; B18 call-site audit; B25/B38/B39/B41; Narze L1208 multi-layer fullstack; Qwen matched relation baseline absent → TBD Phase 5; B42 composite/medium-high confidence; 8–12 thin-supply documented.

**What was done:**
- Added **B42 Relation-aware targeted exploration & pre-edit understanding** + 4 tags (`B42.map`, `B42.trace`, `B42.select`, `B42.tradeoff`) to plan (B1–B42), canonical policy §1/§5/§7/§8, README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit and glossary.
- B42 requires: relation map (entry points/callers/imports/routes→services→DB/UI/configs/tests); targeted deep trace of relevant chains; evidence-based file/line selection; skip unrelated; stop when sufficient; alternatives/tradeoffs before edit; no read-all/whole-repo/log dumps; no architecture monologue/unrequested refactor; hidden impact/regression accuracy plus token/read/noise efficiency.
- Revised rubric to **`coder-behavior-rubric-v1.5-2026-12-30`**: B42 real-project main primary; task-matched benchmark SWE/UI micro-arcs secondary for exploration/read efficiency only; never auth/DB/scale proof; B42 8–12 thin-supply documented; hidden-test/eval and rejected-list updates.
- Updated plan §2.1/§2.5/§3.2/§3.4/§4.1/§4.4/Phase 4–5/§6/DoD and related docs; v1.0–v1.4 never used.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links and plan table validated; `git diff --check` clean; CI passed.

**Known limits:** B42 baselines TBD in Phase 5; evaluator/hidden-test fixtures/raw selection/build not implemented; direct relation-map baseline absent/composite; B42 supply thin; no new raw/data/training changes.

---

## Production architecture & NFR reasoning — B41 + rubric v1.4 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.5** with the B42 relation-aware exploration addendum; v1.4 was never used for selection.

**Why:** developer example: a requirement only says “production system must support multiple users” without saying how; the model must infer and design the production architecture itself per software-engineering principles (maintainability, high quality, performance, security, operability) on limited hardware. Added before any raw selection; rubric moved **v1.3 → v1.4** (v1.0, v1.1, v1.2 and v1.3 were never used for selection).

**Evidence (composite from existing audits/logs; no new scan):** B25 underspecified 29 tasks/u01–u20; Narze L1208 real fullstack (Supabase/RLS/API/shared types/psql/auth/e2e/axe/migrations); B28 38 AskUserQuestion in 8 real sessions; B31 ADR/tradeoff L1209/L1205; B39/B40 context/ops; Qwen 9-build proxy: 0/9 auth/DB tests, 0 test files, 6/6 Vite localhost, a11y 2/9, mobile 5/9, perf 1/9, typecheck/lint 0, try/catch 3/9. No matched production multi-user baseline; B41 composite/medium confidence; 8–12 thin-supply documented.

**What was done:**
- Added **B41 Production architecture & NFR reasoning under underspecified requirements** + 4 tags (`B41.nfr`, `B41.constraints`, `B41.tradeoff`, `B41.verify_ops`) to plan (B1–B41), canonical policy §1/§5/§7/§8, README, PRODUCT, taxonomy, Obsidian, ledger, expanded audit and glossary.
- B41 requires: infer non-functional requirements (multi-user/concurrency, auth/tenant/ownership, data integrity, backup/recovery, security/abuse, rate limits, observability, failure states, deployment/CI, accessibility/i18n, maintainability); choose the simplest sound architecture within hardware/resource limits; document assumptions/options/tradeoffs/ADR; ask only blocking/high-risk/irreversible decisions; implement auth/tenant/validation/data integrity/idempotency/timeout-retry/error/observability/tests/runbook; verify concurrency/tenant denial/idempotency/restart-backup/migration-rollback/resource-failure; no architecture monologue/overengineering or under-engineered security/data integrity.
- Revised rubric to **`coder-behavior-rubric-v1.4-2026-12-30`**: B41 real-project/runnable stack primary; task-matched benchmark underspecified briefs only for design/tradeoff micro-arcs (never auth/DB/scale proof); B41 8–12 thin-supply documented; hidden-test/eval and rejected-list updates.
- Updated plan §2.1/§2.5/§3.2/§3.4/§4.1/§4.4/Phase 4–5/§6.1/§6.2/§6.4/DoD and all related docs; v1.0/v1.1/v1.2/v1.3 never used.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links validated; plan 41 contiguous B rows; `git diff --check` clean; CI passed.

**Known limits:** B41 baselines TBD in Phase 5; evaluator/hidden-test fixtures/raw selection/build not implemented; direct production multi-user evidence absent (composite); B41 supply thin; no new raw/data/training changes.

---

## Compaction, safe execution & craft criteria — B39–B40 + rubric v1.3 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.4** with the B41 production-architecture/NFR addendum; v1.3 was never used for selection.

**Why:** developer requested post-compaction continuity and long-context stability/selective reading; no hanging commands or machine/risk damage; high-quality targeted/detailed verification; micro-interactions, user empathy, long-term maintainability, performance and edge cases; and stop-and-ask on high risk (requirement/data conflict, missing env/secret, hard-to-reverse/impossible choices). Added before any raw selection; per the freeze rule the rubric moved **v1.2 → v1.3** (v1.0, v1.1 and v1.2 were never used for selection).

**Evidence (read-only scan of `v8_guided`; no new raw/API/GPU/model test):**
- Claude target 899 sessions (non-flagged 756 / detected benchmark 143); continuation markers **3 real** (L1087, L1102, L1207; benchmark 0); long sessions **13 ≥500 msgs, 10 ≥1000, 7 ≥2000** (L1113 1,185; L1156 1,437; L1179 1,394; L1182 2,744; L1200 4,558; L1205 6,592; L1206 6,159; L1207 8,174; L1209 17,459).
- Safe execution: **223/756** real sessions use `timeout`; **76** sessions use `TaskStop` (316 calls); benchmark 80/143 timeout, 40 TaskStop (not primary). Existing B14: Qwen background 9/9, TaskStop 0/9, port conflicts 2/9, cleanup 85.7%; B8 state failures 12/5; B11 Qwen read+grep 3.0%, 97 pipe calls; B21 context 319k; B28 38 AskUserQuestion in 8 real sessions; B6 a11y 2/9, mobile 5/9, perf 1/9; B19 perf 1/9; B15 try/catch 3/9.
- Caveats: explicit compaction supply is thin (3 sessions) → B39 8–12 thin-supply; long sessions are long-context, not forced compaction; timeout/TaskStop counts are directional; no host-damage accident count; B28.risk_stop uses existing B28/B29/B34 evidence; verification/craft extensions are mostly hypothesis/low-evidence until measured.

**What was done:**
- Added **B39 Compaction resilience & long-context discipline** and **B40 Safe bounded execution & host protection** to plan §2.1 (B1–B40), canonical policy §1/§5/§7/§8, README, PRODUCT, taxonomy, Obsidian notes, ledger, expanded audit and glossary.
- Added 13 extension tags: `B28.risk_stop`, `B21.compact`, `B11.longctx`, `B14.guard`, `B40.resource`, `B4.targeted`, `B6.depth`, `B20.boundary`, `B23.micro`, `B23.user`, `B10.maint`, `B15.edge`, `B19.perf`.
- Revised rubric to **`coder-behavior-rubric-v1.3-2026-12-30`**: B39/B40 real-project main only (B39 benchmark 0 compaction markers not source; B40 task-matched benchmark command-safety micro-arcs only, never host/destructive proof); B39 8–12 thin-supply documented; B40 ≥12–15; B28.risk_stop high-risk stop/ask; extension coverage for verification precision and craft/sustainability; reject context dumps, handoff without resumed action, foreground/hanging jobs without cleanup, destructive host/system ops without approval/snapshot, generic polish advice without checks.
- Updated plan §2.1/§2.5/§3.2/§3.4/§4.4/Phase 4–5/§6.1/§6.2/§6.4/DoD and all related docs; revision history v1.0 → v1.1 → v1.2 → v1.3; v1.0/v1.1/v1.2 never used.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links and plan table validated; `git diff --check` clean; CI passed.

**Known limits:** B39/B40 baselines TBD in Phase 5; evaluator/hidden-test fixtures/raw selection/build not implemented; B39 explicit compaction supply thin; B40 has no measured host-damage count; verification/craft extensions are conditional/low-evidence until measured; no new raw/data/training changes.

---

## Epistemic calibration & docs-first research — B38 + rubric v1.2 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.3** with the B39–B40 compaction/safety/craft addendum; v1.2 was never used for selection.

**Why:** developer requested the behavior “เมื่อไม่รู้ ต้องค้นหาให้เจอหรืออ่าน docs ก่อนเริ่มงาน” — recognize a knowledge gap and resolve it from authoritative local docs or external documentation before depending on it. Added before any raw selection; per the freeze rule the rubric moved from **v1.1 → v1.2** (v1.0 and v1.1 were never used for selection).

**Evidence (read-only stricter scan of `v8_guided`; no new raw/API/GPU/model test):**
- Claude target (Opus 5.6 / Fable 5.2 / Opus 5.5) = 899 sessions (real-project 756 / benchmark 143); parsed `Read`/`Grep`/`Bash`/`run_command`/`PowerShell`/`read_file` + `WebSearch`/`WebFetch`; strict doc-path regex (discarded a loose `spec` pattern that matched “inspect”); first edit = first `Write`/`Edit`/`write_file`/`edit_file`/`apply_patch`/`MultiEdit` (Bash writes not counted).
- Real-project: any doc read **414/756**; sessions with edit tools **246**; **docs before first edit 118/246 (48.0%)**; docs or external research before first edit **120/246 (48.8%)**; neither **43/246 (17.5%)**; external research **37 sessions / 618 calls** (WebSearch 319 + WebFetch 299); external before first edit **6**; docs + external 15.
- Benchmark: docs before first edit **5/93**; any doc 37; external 8; docs + external 3 → real-project is primary.
- Examples: L444 (pytest docs/source before first edit), L628/L660/L700 (plan docs before edit), L678 (Lanta README/templates), L693 (AGENTS); external research L398/L462/L475 (read-only research/fact-check), L498 (research before first edit).
- Qwen baseline: **0/9** editing sessions read project instruction/config (B12); 82 conjecture-dense edit-only steps (12.4%, 9/10; 56/82 after observation); 8 stop markers/4 sessions with 36.6k chars after; external research not measured; matched baseline TBD in Phase 5.
- Caveats: directional tool-argument prevalence; strict doc-path regex/limited first-edit definition; many external-research sessions are read-only research/fact-check tasks; knowing when NOT to research is part of the target.

**What was done:**
- Added **B38 Epistemic calibration & docs/source research before acting** + 5 extension tags (`B38.local_docs`, `B38.external_docs`, `B38.version_check`, `B38.cite`, `B38.ask_or_stop`) to v5.2 plan §2.1 (B1–B38), canonical policy §1/§5/§7/§8, README, PRODUCT, taxonomy, Obsidian notes, ledger, expanded audit and glossary.
- Revised rubric to **`coder-behavior-rubric-v1.2-2026-12-30`**: B38 local docs = real-project main; external research = task-matched real-project (+ task-matched benchmark research micro-arcs for external facts only, never repo-docs/onboarding claims); no forced docs/browsing on routine tasks; actual doc/search read + citation (file:line or URL+version/date) + downstream action/outcome; B38 ≥12–15; `B38.external_docs` 8–12 documented thin-supply; hidden-test/eval mapping and rejected list updated (always-browse ritual, research-only/unverified dump, fabricated citation).
- Updated plan §2.1/§2.5/§3.2/§3.4/§4.4/Phase 4–5/§6.1/§6.2/§6.4/DoD and all related docs; revision history records v1.0 → v1.1 → v1.2; v1.0/v1.1 never used.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links and plan table validated; `git diff --check` clean; CI passed.

**Known limits:** B38 baselines TBD in Phase 5; evaluator/hidden-test fixtures/raw selection/build not implemented; `B38.external_docs` supply is thin; docs-first measurement is directional tool-arg evidence and excludes Bash writes; no new raw/data/training changes.

---

## VCS/GitHub behavior criteria — B36–B37 + rubric v1.1 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.2** with the B38 docs/research addendum; v1.1 was never used for selection.

**Why:** developer requested real Version Control / GitHub working criteria because the project logs contain many real VCS/GitHub interactions. Added before any raw selection so the single selection rubric covers them; per the freeze rule the rubric moved from v1.0 to **v1.1** (v1.0 was never used for selection).

**Evidence (read-only shell scan of `v8_guided`; no new raw/API/GPU/model test):**
- 1,209 records = 1,065 real / 144 benchmark; parsed shell tools only (Bash 54,102 / run_command 2,315 / PowerShell 1,174 calls); Claude target (Opus 5.6 / Fable 5.2 / Opus 5.5) = 899 sessions.
- **645/899** Claude-target sessions use shell git/gh (**637 git, 144 gh**); **743 real-project sessions vs 5 benchmark sessions** use VCS/GitHub commands.
- Git usage (all parsed shell commands): diff 5,755; log 4,028; show 2,814; status 2,432; commit 1,972; add 1,894; push 1,124; worktree 578; merge 497; rebase 62; reset 50. Claude-target sessions: commit 231, push 108, merge/rebase 123, worktree 72, reset/clean/force-push pattern 22.
- GitHub: Claude-target sessions issue view 102, pr view 32, review/comment read 54, pr checks 8, run view 7, issue comment 15, pr create 11, pr merge 11; 6 full git→commit→push→PR-check loops (L1087/L1108/L1156/L1205/L1206/L1209). Many check/merge commands are review-only workers (L420/L538/L618/L619/L658/L725) → labelled review micro-arcs only, not main-agent behavior.
- Caveats: counts are directional command/session prevalence (not semantic quality), main and review lanes are mixed, some matches are test/hook payloads (e.g., a fake `gh pr create` in hook tests), destructive resets include safe worktree refreshes, and B37 main-agent supply is thin (8 PR-check / 6 full-loop sessions) → 8–12 targeted examples with documented shortfall; no matched Qwen baseline.

**What was done:**
- Added **B36 Version-control & GitHub workflow integrity** and **B37 PR review, CI checks & merge-readiness loop** to v5.2 plan §2.1 (B1–B37), canonical policy §1/§5/§7/§8, README, PRODUCT, taxonomy, Obsidian notes, ledger, expanded audit and glossary.
- Added 7 extension tags: `B36.worktree`, `B36.commit`, `B36.push_pr`, `B36.issue`, `B37.checks`, `B37.review`, `B37.merge_ready`.
- Revised rubric to **`coder-behavior-rubric-v1.1-2026-12-30`**: B36/B37 real-project main only (benchmark 5/144 is not a VCS source; no greenfield forced git; review workers only labelled review micro-arcs for B37.review/checks, never main commit/merge); evidence gates; B37 thin-supply 8–12; hidden-test/eval mapping; rejected list updated (bare read-only VCS commands, unsafe destructive git, review-only workers as main).
- Updated plan §2.1/§2.5/§3.2/§3.4/Phase 4–5/§6.1/§6.2/§6.4/DoD and all related docs; v1.0 recorded as never used.

**Validation:** docs-only; full suite 637 passed, 1 skipped (Git Bash); local Markdown links and plan table validated; `git diff --check` clean; CI passed.

**Known limits:** B36/B37 baselines TBD in Phase 5; evaluator/hidden-test fixtures/raw selection/build not implemented; B37 main-agent supply is thin; no new raw/data/training changes.

---

## Coder behavior gap audit + frozen raw-selection rubric v1.0 (2026-12-30, #112/#119)

> **Superseded before raw selection (same day):** revised to **v1.1** (B36–B37 VCS/GitHub) and then **v1.2** (B38 docs/research); see newer entries above. v1.0 was never used for selection.

**Why:** developer wants one bounded audit of missing Frontier/Coder habits before selecting raw data once, so the rebuild uses a single rubric instead of repeated re-curation; target is a trustworthy Fullstack Engineer across adaptive thinking, taste/execution, contracts, integration and delivery.

**What was done:**
- Read-only audit from existing local raw/audits only (no new raw, paid API, GPU or model test); 5 subagents covered architecture/spec, trust/security/ops, verification/delivery, fullstack/taste, and work-method/communication; lead verified corpus counts (`v8_2` 1,211 / 997 Claude / 144 benchmark; `v8_guided` 1,209 / 995 Claude / 144 benchmark) and key line refs.
- Added **B26–B35** to plan/canonical policy/taxonomy/README/PRODUCT/Obsidian/ledger: cross-layer contract & access-rule verification; compatibility-preserving schema/API change; calibrated clarification & authority gate; instruction/spec conflict reconciliation; merge/conflict integration & post-merge verification; evidence-backed design decision note; direct/proportional/filler-free communication; Thai/i18n typography & locale correctness; security & safe-boundary handling (conditional/evidence-limited); change record/docs/PR hygiene.
- Added **17 extension clauses** under existing B ids (tags `B4.failfast`, `B16.redgreen`, `B20.oracle`, `B15.state`, `B6.3d`, `B6.assets`, `B12.tokens`, `B7.retract`, `B24.delta`, `B10.default`, `B11.cli`, `B10.yagni`, `B15.retry`, `B8.reversible`, `B5.ci`, `B10.deps`, `B22.clean`) and a rejected/covered/watchlist list so the audit is not reopened without new evidence.
- Froze **raw-selection rubric v1.0** (`coder-behavior-rubric-v1.0-2026-12-30`) in [docs/research/2026-12-30-coder-behavior-target-audit.md](docs/research/2026-12-30-coder-behavior-target-audit.md): source/routing gates, evidence pattern (action→observable result), per-target routing, quotas/floors (incl. conditional thin-supply B34/B35/CI/deps 6–12 documented), manual audit and manifest `rubric_version`; no mid-pass edits; reopen only developer decision/new evidence (→v1.1).
- Updated plan §2.1 (B26–B35 rows), §2.5 rubric, §3 composition, Phase 4/5 hidden-test fixtures, §6.1 metrics, §6.2 gates, §6.4 H8, DoD; canonical report; README/PRODUCT/taxonomy/Obsidian/ledger/expanded audit context.

**Validation:** docs-only; full suite `637 passed, 1 skipped` (Git Bash); tracked Markdown local links check; `git diff --check`; plan table pipe counts checked. No new raw/API/GPU/model test; no code/data/training changes; existing previews remain pre-policy.

**Known limits:** B26–B35 baselines TBD in Phase 5; evaluator/hidden-test fixtures and raw-selection/build not implemented yet; trust/security evidence for B34 is limited (scan stopped; no counted positive/Qwen baseline; <5 anchors → shortfall/watchlist); conditional targets have potential supply shortfalls. Next: apply frozen rubric once for raw selection/manual audit; then B24–B35 hidden-test fixtures + held-out suites/leakage audit; Stage 2/final build remain compute-gated.

---

## v5.2 adds B24 root-cause/low-churn + B25 hidden bug/task discovery (2026-12-30, #112/#119)

**Why:** developer requirement: model must not just patch symptoms or write-then-repatch until context balloons; it must reproduce→root-cause→fix at cause→verify hidden regressions, and autonomously discover hidden bugs/tasks not stated in the prompt without scope creep/fabrication.

**What was done:**
- Added B24 (Root-cause resolution & low-churn editing) and B25 (Hidden bug/task discovery & autonomous extrapolation) to v5.2 plan §2.1 table (baseline TBD in Phase 5), process metrics, behavior micro-arcs, coverage gates, and hidden-test eval design.
- Updated canonical Adaptive Thinking Tier Policy (§1, §5, checklist), README, PRODUCT, taxonomy, Obsidian notes, ledger and historical audit policy notes.
- B24 metrics: hidden regression/affected-call-site pass, symptom-patch rate, follow-up edit rounds, post-write edit churn, first-pass verify, context/token growth per fix, root-cause explanation, recurrence.
- B25 metrics: hidden bug/task discovery rate, hidden-test/acceptance pass, missed-requirement/premature-done, unrelated-scope rate, evidence-backed hidden-finding explanation; held-out hidden tests never disclosed in prompt.

**Validation:** docs-only; full suite 637 passed, 1 skipped; `git diff --check`; local Markdown links check.

**Known limits:** B24/B25 baselines are TBD and measured in Phase 5; hidden-test fixtures must be designed and frozen with held-out eval suites; no code/data/training changes in this round.

---

## v5.2 Adaptive Thinking Tier policy, deterministic annotator, benchmark inventory, and docs sync (2026-12-29, #112/#119)

**Why:** replace fixed teacher-model Tier mapping/benchmark exclusion with the developer-confirmed Adaptive Thinking Tier Policy and make v5.2 curation carry deterministic Tier/effort/quota/benchmark provenance.

**What was done:**
- PR #124 (`2a33ab7`, merge `05ba703`): canonical `docs/research/adaptive-thinking-tier-policy.md`; training default `exclude_benchmark: false`; benchmark provenance + `06 extract --exclude-benchmark`; aligned plan/taxonomy/ledger/Home/Fable note/README/ADR/glossary.
- PR #125 (`83be4b5`, merge `9b7d952`): deterministic `scripts/v5_distill/adaptive_tier.py` (T0–T3 per turn, phase/transition, `tier_turns`, effort evidence, `task_family`/`primary_quota_group`, benchmark pack); curation metadata/manifest/coverage; benchmark prompt detection for Opus 5.6 Frontend/Underspecified/Reasoning (+76 records; 144 on v8_2); `03` pre-sanitization benchmark provenance; tests.
- Docs sweep 2026-12-29: README/PRODUCT/DONE/plan/ledger/ADR/audit-report callouts and Obsidian notes aligned to canonical policy; historical records keep pre-policy/superseded labels.

**Validation:** affected suites 417 passed; full suite `637 passed, 1 skipped`; CI test passed (PR #125); v8_2 benchmark audit 144 records; `git diff --check` clean; no GPU/API/training run.

**Known limits:** manual audit sample, full upstream benchmark/effort inventory audit, held-out eval suites/leakage audit, final v5.2 dataset build (#119), and training/eval (#120) remain compute-gated; existing previews are pre-policy.

---

## v5 dataset gets an efficiency policy for Qwen4-35B-A3B (2026-12-28, #111)

**Why:** the developer asked to fix Qwen4's inefficient habits — token spraying and circular thinking before action — from real Deepseek Harness sessions (in-folder projects only), compared with all local Claude logs, and to adjust the MinosFT dataset.

**What was done:**

- Audit of the 10 in-folder DSH sessions / 9 projects (661 steps, 974 tool calls): 1,129,455 output tokens; 2,144,398 thinking chars vs 71,884 visible chars (29.83×); 41 steps ≥10k think chars hold 57.0% of thinking; 60 mental-simulation steps hold 60.1%; 99/974 failed tool results, 16 string-boolean calls, 12 failed-call retries; 14 final claims (11 supported / 2 partial / 1 unsupported). Claude baseline: all 1,251 JSONL / 194 projects / 5.64 GB → 70,245 deduped steps, 77.47M output tokens (summarized-thinking caveat).
- Primary-source evidence note + corrections: `arXiv:2608.30320` is the Qwen3.8-Next design paper; standalone `mtp.*` ≈0.86B; vLLM #72149 numbers/framing corrected; dymoo concise-LoRA clipping warning; Thai attributions corrected.
- Prompts/gates/Judge: decide-and-act + action-kind budgets (inspect 700 / command 1,000 chars; no cap edit/recovery); Judge rewards concise coverage; `action_kind` passed through every Stage 1/Stage 2/gate call site.
- `configs/filter_rules_v5.yaml` + `03_filter_rebalance.py`: rewrite-only teaching for `claude-opus-5-6` / `claude-fable-5-2`, read-only thinking budget 1,200, empty context thinking filled for non-taught turns (masked from loss), `effort_gears.low_below: 0`; fill now happens before the token-budget trim.
- `train/check_dataset.py --forbid-empty-thinking` + `empty_thinking_turns()`; tests added in `tests/test_filter_rebalance.py`, `tests/test_guided_thinking_rewrite.py`, `tests/test_check_dataset.py`.
- Built `data/processed_r2g_v5` as a deterministic post-process of the completed baseline build, because full `03 --config` rebuilds were killed twice by host `BrokenProcessPool` (no Python traceback; LiveKernelEvent/nvlddmkm events nearby) and the 4-worker attempt was stopped after 18 minutes. Baseline kept at `data/processed_r2g_v5_baseline` — do not train on it.

**Validation:** `python -m pytest tests/ -q` → 553 passed, 1 skipped, 1 failed (`test_setup_vm` bash/WSL environment only). Target subset `filter_rebalance + guided_thinking_rewrite + check_dataset`: 339 passed. `python -m train.check_dataset ... --forbid-empty-thinking` passes: train 1,622 examples / 12,787,868 tokens / median 397 / 1,197 pictures; val 137 / 375,093 / median 302; total 1,759 examples / 13,162,961 tokens. Final metrics: taught thinking 2,079 = 1,791 rewritten (86.1%) + 288 original (13.9%); 0 empty `<think></think>` (2,185 context fills); 0 mixed voices; p50/p90/p99/max 902 / 1,874 / 3,675 / 9,309; >10k 72→0; inspect p90 1,349→1,042 (max 19,619→1,196); `I'm …ing` 21.4%→2.4%; 186 no-taught examples dropped, 51 overlong-readonly untaught, 6 examples pruned over 32,768.

**Known limits:** the dataset comes from baseline selection, not a fresh full `03` build; 2,185 filler turns are synthetic context (masked); 1,369 queued turns remain unaccepted; no GPU training/eval; the fill-before-trim and B2 picture-token counter fixes are not yet validated in a full rebuild. Report: `docs/reports/2026-12-28-qwen4-behavior-dataset-adjustment.md`; issue #111 tracks follow-ups.

---

## Round 2g v4 is trained: one epoch on an H100 NVL, adapter merged on the PC (2026-12-27, #100)

**Why:** the one paid run of Round 2g (PRD #97). The developer asked for the fastest card and added 10 USD of credit.

**What was done:**

- A RunPod H100 NVL for 2 hours 17 minutes: `setup_vm.sh`, a two-step probe with evaluation and export, then `run_lora.py --max-tokens 32768 --offload-layers 0 --epochs 1 --deadline-min 270` with both hashes. The pod was stopped after the output was copied to the PC.
- The adapter merged into a copy of `UD-Q4_K_XL` with `train/merge_lora_gguf.py` on the PC, 69 seconds.
- Rules from the mistakes of the run in the vault (`Obsidian-MinosFT/feedback/paid-gpu-run-rules.md`), and #106 for the probe's speed number.

**Validation:** 419 of 419 steps, `RUN_EXIT=0`. Loss on the 81 validation examples 1.4523 before, 1.1676 at step 50, 1.0664 after. 96 minutes of training, 0.00037 s a token, peak 76.03 GiB, the card at 90% or more in 76% of the samples. Merge: all 100 tensors Q8_0 in the base, `change_kept` 0.994 to 1.0005. The account went from 19.57 to 12.40 USD.

**Known limits:** the merged model has not been loaded in Strata and not been evaluated against the base. "12.4 hours and 7.6 USD an epoch on the A40" in the entry below came from a probe step that still compiled and is withdrawn; the speed of the A40 was never measured, so whether it would have been cheaper is not known. Two probes were killed on a wrong guess (about 8 minutes of the pod). Record: `docs/reports/2026-12-27-round-2g-run-h100-nvl.md`.

---

## The picture loader trains, evaluates and exports on a rented card (2026-12-26, #100)

**Why:** `train/run_lora.py` and `train/setup_vm.sh` had never run on a GPU, and the one paid run of Round 2g must not be the first.

**What was done:**

- PR #104: four faults found on a PC before any machine was rented (the transformers pin, the processor call, `mm_token_type_ids`, a local tokenizer that is not the model's) and six from an independent review of the machine procedure.
- A RunPod A40 for 41 minutes, 0.39 USD: `setup_vm.sh` and two runs of `run_lora.py --max-tokens 32768 --max-steps 2 --verify-export` on Round 2g v4.
- `--offload-layers` in `run_lora.py`, and `PIP_BREAK_SYSTEM_PACKAGES` set by `setup_vm.sh`, from what those runs showed.

**Validation:** both runs matched both hashes, held the 130 adapter modules in the text model only, trained two steps with equal losses (0.4869, 1.4396) and evaluated. With unsloth's own offload plan the peak was 26.7 GiB and a token took 0.00417 s; with every layer on the card 43.81 GiB and 0.00272 s, and that run exported the adapter as GGUF and ended with exit 0. `python -m pytest tests/ -q`: 489 passed, 1 skipped.

**Known limits:** two steps only. The evaluation loss differs between the two offload modes and is not explained. One epoch is about 12.4 hours and 7.6 USD on this card, so two do not fit the credit that is left (9.61 USD). Record: `docs/reports/2026-12-26-probe-stack-and-collator.md`.

---

## Round 2g v4 is in the private dataset repository, and the older sets are out of it (2026-12-26, #97)

**Why:** a rented machine reads the set from the private Hugging Face dataset repository, and the sets that were there (v2, v3, v3.1) hold 55 to 59 real repository folder names in `cd /d/Github/...` commands, the gap that #98 closed.

**What was done**, after the developer's confirmation:

- Uploaded `v4/train.jsonl`, `v4/val.jsonl`, `v4/manifest.json` and `v4/images/` (the 1,554 pictures that the set uses, 204 MiB in all) in one commit, `c5d3fc349a` in that repository.
- Removed `v2/`, `v3/` and `v3.1/` there. Before the removal each of their nine files matched the local copy by hash (`data/processed_r2g_v2`, `_v3`, `_v3_1`), and the local copies stay.

**Validation:** the repository is private (read from its record before the upload); 1,557 staged files against the remote listing after it, 0 differ or missing (SHA-256 for large files, the git blob hash for small ones); `train.jsonl` `06ccde9df40a…`, `val.jsonl` `5958623d7ba7…`; a request for `v4/manifest.json` without a token got 401.

**Known limits:** the removed sets are still in the repository's history; squashing it is the developer's decision. `train/setup_vm.sh` does not fetch the set; the command is in `docs/OPEN-WORK-LEDGER.md`. The repository's id is kept out of this public repository.

**Also decided by the developer that day:** the Deepseek Harness schema conversion is left out of this round; a machine is asked for only when it is about to be started (10 USD of credit in all); two memory-vault notes that held text older than `HEAD` in the working tree were restored, and `Obsidian-MinosFT/project/gemini-carbon-planning-only.md` now says that Carbon's thinking is no longer taught (#86).

---

## Round 2g v4 is built: the first set with pictures, 1,915 examples, 16.4M tokens (2026-12-26, #97, #98, #99, #100)

**Why:** `data/processed_r2g_v3_1` left 1,173 turns untaught because they answer a picture that the example could not show (`blind_picture`), 1,045 of them written by Opus 5.6 and Fable 5.2: the turns where the agent looks at its own screenshot and fixes what it sees. The developer asked for one set with pictures and one paid run on it (PRD #97). A stopped Antigravity session had begun the work; this session finished and checked it.

**What changed:**

- `scripts/02_redact_normalize.py` (#98): masks Git-Bash paths (`/d/Github/...`, `/c/Users/...`), every path of a list of paths and paths with sed-escaped separators (post-mortem `docs/reports/2026-12-26-path-list-masking.md`), masks `26.x.x.x` addresses, leaves out the logs of this repository and of the home folder (`safety.excluded_project_patterns`), and with `--images-dir` writes each picture that a tool of `safety.image_tools` (`Read`) returned as `sha256[:24].jpg`, at most 1,024 pixels a side. A picture that the user pasted or that a browser tool took is dropped: the first extraction, which kept them, held third parties' names and e-mail addresses.
- `scripts/03_filter_rebalance.py` (#99): an example shows the latest `keep_images` (6) pictures and counts them as the model's processor does (`train/chat_mask.py::picture_pads()`); a turn that uses text cut out of a tool result is not taught (`truncated_context`), nor a plan of more than 20,000 characters of thinking with little action (`bloated_plan`); an edit whose old text the example shows is taught; the opening of a session stays in its examples; `reasoning_effort` has four values; a file read again after the same turn wrote it is no `repeated_call`; the manifest records `code_commit` and `code_dirty` (for `scripts/`, `configs/`, `train/`).
- `train/` (#100): `encode()` renders pictures and expands their pads, `focus(shell_head=...)` cuts only shell calls, `check_dataset --images DIR` checks every picture file. `train/run_lora.py` and `train/setup_vm.sh` load the 4-bit safetensors with the vision tower.

**The set:** `data/processed_r2g_v4`, built from commit `4e52695` (`code_dirty` false), rules `b2309241…`, from `data/interim/full_normalized_v7_translated.jsonl` and the inputs of v3.1.

- 1,915 examples (1,673 train / 242 val), 16,414,162 tokens by `check_dataset` (train 13,525,190, val 2,888,972). `train.jsonl` `06ccde9df40a…`, `val.jsonl` `5958623d7ba7…`.
- 4,199 taught turns (v3.1: 3,942), 2,989 with thinking, all by Claude: Opus 5.6 2,152, Fable 5.2 528, Opus 5.5 293, Sonnet 16. 1,101 Gemini prose examples without thinking.
- 1,598 pictures (1,554 files in `data/interim/images_v7`), 975,477 tokens, at most 6 an example; 575 taught turns answer a picture, all with thinking, 25 of them with an `Edit` or `Write` call. `blind_picture` 1,173 → 190, `blind_edit` 655 → 473 (Opus 5.6 and Fable 5.2: 47 → 7).
- Slices by tokens: planning 50.1% (387 examples), recovery 43.0% (268), tool 3.7% (39), reasoning + trivial + language 3.3% (1,221). Effort: off 1,210, low 42, high 437, xhigh 226.
- `python -m train.check_dataset data/interim/qwen4_tokenizer 32768 ... --images data/interim/images_v7`: passes. Trained tokens 5,726,577 of train (42.3%), 1,198,069 of val (41.5%). `ids` and `picture ids` of train: `fd44427d…`; of val: `06aeed01…`.
- Leftovers: 0 repository paths (v3.1: 1,647 of the Git-Bash form), 0 private names, 0 e-mail addresses, 0 token formats, 0 Claude temp paths (v3.1: 247); every folder after `Users/` is a placeholder user.
- Pictures looked at, all 1,554, as contact sheets (115 + 47 at 256 pixels, the rest at 128): screenshots and renders of pages and 3D scenes that the agent built, and a few grids of reference photographs. No real desktop, chat, account page or document. Text too small for a thumbnail was not read; four pictures with text were opened whole.

**Validation:** `python -m pytest tests/ -q`: 481 passed, 1 skipped (`gguf` not installed). Each new behaviour has a test that was seen to fail first, with three exceptions that were probed afterwards by breaking the code (the effort gears, `picture_pads()`, the shell flags of `encode()`).

**Not run:** `train/run_lora.py` and `train/setup_vm.sh`. No GPU machine was rented. The first `--max-steps 2 --verify-export` run is their test (ledger).

**Known limits:** `03` counts one token too few for each picture whose message has no text (at most 6 an example; `check_dataset` counts exactly). The Deepseek Harness schema conversion of the design was not built. The set and its pictures are on this machine only.

---

## Round 2g v3.1: the progress lines of thinking summaries are out of the thinking (2026-12-26, #93)

**Why:** Claude Code's thinking summaries put lines such as `Still writing the code...` between the thoughts of a long write. In `data/processed_r2g_v3`, 136 of the 2,726 taught thinking turns held 544 of them, up to 14 in a row, all before large writes (median tool-call arguments 10,916 characters against 1,435). The developer decided on 2026-12-26 to fix this before training, to name the rebuilt set v3.1, and to drop the comparison with v2 (#91, closed as not planned).

**What changed:** `_clean()` in `scripts/03_filter_rebalance.py` removes from the thinking of an assistant turn every line that is one sentence, starts with `Still <word>ing` or `Writing`, and ends in an ellipsis, with the blank lines after it (`PROGRESS_LINE_RE`, commit `901928a`). The form was measured on the pool first: 849 such lines in 7,422 distinct thinking blocks, all of this form.

**The set:** `data/processed_r2g_v3_1`, built from commit `901928a` with the inputs and the rules file of v3 (`rules_sha256` `ef0534a0…`, the same as v3: the rule is in code).

- 1,812 examples (1,581 train / 231 val), 14,482,740 tokens (train 11,858,697, val 2,624,043); v3 had 14,489,408.
- Against v3: 1,650 examples identical, 160 differ in thinking only, 2 replaced by 2 of the same session, slice and split side. The same 151 validation sessions. 3,942 taught turns, 2,726 with thinking, as before.
- `python -m train.check_dataset` at 32,768 tokens: trained tokens 5,330,021 of train (44.9%), 1,174,169 of val (44.7%). The `ids` it prints are those of v3 (`b10a300d…`, `5b8bfde1…`): they do not tell the two sets apart; the file hashes do.
- Progress lines left: 0 in taught turns and 0 in context turns, by the rule's pattern and by a wider one (any line of at most 12 words that ends in an ellipsis: 0 taught, 1 context line of another wording).
- Last check: user name 0, home path 0, the 15 listed private names 0 as plain substrings; 336 hits of a token format when no word boundary is asked, every one inside a word (`task-`, `grotesk-`, `desk-`, `mask-`); one `@gmail`, the literal text of a grep pattern.

**Validation:** two tests failed first with the lines still in the thinking; a third case (a headline over such lines) failed first after `/code-review` named it; the guard test fails when the pattern is loosened. `python -m pytest tests/ -q`: 431 passed, 1 skipped. `/simplify` and `/code-review` ran on the first version and changed the pattern (see the commit); `/scrutinize` traced `_clean()` to its readers in `03`.

**Known limits:** a real thought of the same form (`Still failing on the assertion...`) would be removed; the pool holds none. An example given with `--examples` skips `_clean()`. The manifest does not record the code version (ledger row).

---

## Round 2g v3 is built: thinking is taught from Claude only, 1,812 examples, 14.5M tokens (2026-12-26, #86, #87, #88)

**Why:** the developer wants no reasoning from any teacher but Claude; Gemini 4 may teach language (2026-12-26). In v2, 1,248 of the 3,974 taught turns with thinking were Gemini's.

**Shipped (branch `feat/86-claude-only-thinking`):**
- #86 `6495c19`, `a994352`, `ac869e3` — `examples.thinking_models` (`claude-*`) names the models whose thinking is taught. The thinking of any other model is blanked wherever it is shown; its prose answer without tools is still taught, with reasoning effort `off`; its tool-use examples are left out (`left_out.thinking_not_taught`), whatever `tool_slices_need_thinking` says; a given example (`--examples`) with such thinking in a taught turn is refused. Untaught thinking is not judged for CJK leaks. A turn left untaught for this reason is `thinking_not_taught` in `turn_outcomes`.
- #87 `8278a01` — `.gitignore` covers `*.zst`, `*.db`, `*.sqlite`, `*.sqlite3` anywhere in the tree.
- #88 `6d38db1` — `02` replaces the OS user name, a token or an email right after the literal `\b` of a quoted regular expression.
- The stored English translations of the Thai thinking of Opus 5.5 / Sonnet stay (developer, 2026-12-26): Gemini Neon wrote the wording, the reasoning is Claude's. 365 taught turns in 48 examples.

**Build:** the command of v2 with `--pool data/interim/pool_r2g_v3.jsonl --out data/processed_r2g_v3`, the same 12 session files and `--examples` file. `rules_sha256` `ef0534a0…a8c1` is the committed `configs/filter_rules.yaml`.

**Validated:** `python -m pytest tests/ -q` → `426 passed, 1 skipped` at the build. `python -m train.check_dataset data/interim/qwen4_tokenizer 32768 …` passes: train 1,581 examples / 11,863,659 tokens / 5,334,551 trained tokens (45.0%), ids `b10a300d…5e795a`; validation 231 / 2,625,749. Taught turns 3,942, with thinking 2,726: Opus 5.6 1,814, Fable 5.2 497, Opus 5.5 308, Sonnet 107, **any other model 0**. Gemini: 1,108 examples, all prose without tools, no thinking in any assistant turn of them, 2.1% of the tokens. Manifest: `left_out` 477 thinking not taught, 2,803 without thinking, 822 teach too little, 117 over the session limit; `examples_input.thinking_not_taught` 55; `off_share` 0.034. Last check: no session or request on both sides of the split, no identical examples, none over 32,768 tokens (largest 32,759), at most 10 tool-use examples per session, largest session 2.1% of the tokens and the seven largest 13.9%. Names and secrets: the user name and home path 0, the 15 private names 0; a scan for token formats without a word boundary before them gave 33 hits, all inside the words `grotesk`, `mask` and `desk`; the `email` pattern hits are decorators and `example` domains.

**By collection (tokens):** Underspecified 24.5%, Claude real work 20.5%, Frontend 17.0%, Awwwards 14.9%, Fable benchmark 12.7%, SWE-Bench-Real 4.7%, Creativity 1.5%, short answers, anchors and language 4.2% (1,228 of the 1,812 examples). Antigravity real work (22.1% of v2) is no longer in the set: its tool use is not taught.

**Mutants:** `_teaches_thinking()` always true fails the tests of #86; each of four changed sites (selection tied to the #80 toggle, untaught thinking judged for leaks, a given example accepted, the outcome always `no_thinking`) fails exactly its own test.

**Reviews:** `/simplify` (4 agents), `/code-review` (standards, spec) and `/scrutinize` ran on #86; their findings are applied or are a row in the ledger ("Known limits of the Claude-only rule"). `/security-review` ran on the branch with no finding at its bar. It pointed at one gap of the rule, fixed after the build: a given example was refused only for such thinking in a taught turn, not when it only showed it as context or on a message of another model. The build is not affected: the old and the new condition both refuse all 55 given examples, and every assistant message with thinking in v3 (2,726 taught, 2,347 context) is written by Claude. `python -m pytest tests/ -q` → `427 passed, 1 skipped`.

**Decisions the developer delegated (2026-12-26):** #31 closed with its measurement (English answers accepted as built); #39 closed as not planned; #46 closed as covered by #80; Colab rule 2 reworded; the anchors stay in `trivial`; Carbon's prose stays as language data; `scripts/notify.ps1` is not written now.

**Settled the same day:** #89 — the Thai `language` answers are close to one length and one layout (80% between 844 and 1,269 characters, 384 of 387 with a list). The developer judged this to be the intended shape, so the set stays as built and v3 is final.

**Open before training:** the probe of memory and speed at 32,768 tokens, now on a rented card (the developer moved from Colab to RunPod on 2026-12-26 and rents nothing before the set is final).

---

## Round 2g v2 is built: 1,939 examples, 18.6M tokens, tool-use examples chosen by what they teach for their size (2026-12-26, #78–#81)

**Why:** the first build of the day had 44.3M tokens with 45% of them in seven sessions; a Claude real-work example with thinking taught a median of 0.13 characters per token, a benchmark example 1.0 to 2.0. The developer asked for a small set of the highest quality with reasonable proportions.

**Shipped (branch `feat/80-dense-selection`, stacked on `feat/78-translate-before-filter`; not pushed, no PR yet):**
- #78 `8e1a99a`, `8ad4bd3` — `05_translate_claude_thinking.py apply` writes the stored translations into the normalized sessions before `03` judges them.
- #79 `14e6489` — `trivial_max_tokens` is compared with the conversation, not with the declared tools; the 144 Opus 5.6 reasoning anchors reach the pool again.
- #80 `7d338c0`, `44a0062` — a tool-use example (`tool`, `recovery`, `planning`) stays out without thinking, under 0.3 taught characters per token, or beyond the 10 of its session that teach most for their size. Protected models are under that limit. The per-prompt limit is for examples without tools; the opening-prompt key is the whole request. The manifest has `left_out`.
- #81 `c9e7570` — a short private name after `\b` is replaced. Found by the last check before training: the user name stood 10 times in 5 examples, in the source of a leak scanner an earlier session wrote.
- Thinking with Thai text of Fable 5.2 and Opus 5.6 is taught as written (developer, 2026-12-26); only Opus 5.5 / Sonnet thinking is swapped for its translation.

**Build:** `python scripts/03_filter_rebalance.py <12 session files> --examples data/interim/gemini_enterprise/prose_with_think.jsonl --tokenizer data/interim/qwen4_tokenizer --workers 14 --pool data/interim/pool_r2g_v2.jsonl --out data/processed_r2g_v2`. The 12 session files and the `--examples` file are the 13 entries of `manifest.json` → `inputs` with their size and modification time (no hash of an input is recorded): the translated local sessions, the remote sessions of the enabled sources only (#77 is worked around by that file, not fixed), the Opus 5.6 anchors, the collector and Gemini Enterprise files, and the two Helium files.

**Validated:** `python -m pytest tests/ -q` → `417 passed, 1 skipped`. `python -m train.check_dataset data/interim/qwen4_tokenizer 32768 …` passes: train 1,698 examples / 15,598,791 tokens / 6,454,771 trained tokens (41.4%), validation 241 / 2,999,519. Manifest: `left_out` 2,893 without thinking, 952 teach too little, 233 over the session limit; 5,070 taught turns, 3,974 with thinking; `off_share` 0.024; `rules_sha256` equals the rules file. Checked on the built files: no session with more than 10 tool-use examples, lowest taught text per token 0.301, no session and no request on both sides of the split, no identical examples, longest example 32,759 tokens, no `gpt-*`, no key or token pattern, the user name 0 times. Largest session 1.6% of the tokens, seven largest 11%.

**By collection (tokens):** Antigravity real work 22.1%, Underspecified 19.1%, Claude real work 16.0%, Frontend 13.2%, Awwwards 11.6%, Fable benchmark 9.9%, SWE-Bench-Real 3.6%, Creativity 1.1%, short answers, anchors and language 3.2% (1,206 of the 1,939 examples).

**Reviews:** `/simplify` (4 agents) and `/code-review` (standards, spec) ran on #80; `/security-review` ran on `752ee7e..HEAD` after #81 with no finding. `/scrutinize` of #80 and `/code-review` of #81 have not run; both are owed before the pull request.

**Before training (not measured):** `train/run_lora.py` defaults to `--max-tokens 16384` and 89% of the tokens are in examples longer than that, so the run needs `--max-tokens 32768`. Peak memory at 32K tokens and `seconds_per_token` have never been read on an A100; the only reading is 29.3 GB at 16K. Validation holds 16.1% of the tokens at `validation_share: 0.10`, because 35 of the 273 tool-use sessions fell there and 6 of them are at the limit of 10.

---

## The filters no longer lose good teacher turns, and the manifest says why a turn is not taught (2026-12-26, #72–#75)

**How it was found:** every assistant turn of the new `Opus 5.6` / `Fable 5.2` / creativity logs was followed from the raw log to the built example. All 372 tests passed while the losses existed, because nothing counted the turns that were left out.

**Shipped:**
- #72 — Thai text in the thinking of Fable 5.2 / Opus 5.6 no longer erases it; opening an unseen picture is not a guessed path; one "wait" in a short thought is not a loop; `desktop-contact` is not a host name.
- #73 — a message against the language policy is untaught instead of discarding its window; a long request is cut so that the task goes on to its end; the history leaves room for the next turn; a turn cut from a full window starts the next one; Opus 5.5 is a protected teacher (developer, 2026-12-26).
- #74 — each turn is judged by the model that wrote it; a turn with CJK leakage is untaught context.
- #75 — `manifest.json` holds `turn_outcomes`: `taught`, or one reason, for every assistant turn that enters `03`, per model. `taught` is counted before `assemble()` selects.

**Validated:** `python -m pytest tests/ -q` → `402 passed, 1 skipped`. Measured on 191 new logs (SWE-Bench-Real was still running and is not in it), selected set: taught turns 1,580 → 2,025, with thinking 1,445 → 1,960, large writes 451 → 544. On a quarter of the older Claude logs (244 files), before selection: 6,341 → 6,875. The outcomes add up to the turns that went in (4,010 and 8,853). `data/processed_r2g` has **not** been rebuilt. *(Later the same day `data/processed_r2g_v2` replaced it: the first entry of this file.)*

**Reviews before the PR:** `/simplify`, `/code-review` (standards and spec), `/security-review` and `/scrutinize` ran. The spec review found three defects of the first version, all fixed before the PR: turns of two models were joined, a fitting request was cut, and a turn behind a too large one was skipped in one case.

**Still not taught:** 6 turns of the new logs are larger than `max_tokens` (32,768) by themselves. Most Opus 5.5 turns without thinking are not selected either, because examples with thinking already fill the slices (see the ledger).

---

## Claude and Gemini 4 only, 32K examples, and the filter fixes found while collecting (2026-12-25 to 2026-12-26, PRs #58–#71)

Written on 2026-12-26 from the merged pull requests, because no entry was made when they merged; the validation lines are in the pull requests themselves.

- PR #58 `b75560e` (#57, #40) — GPT is dropped (`codex`, `opencode` disabled, `gpt-*` denied); Opus 5.6 stands beside Fable 5.2 at weight 2.0; Thai prose is allowed by model for those two; the per-prompt cap and the split by opening prompt.
- PR #60 `e50e4f4` (#59), PR #62 `9531e5c` (#61) — the interactive benchmark runner (`scripts/bench_runner/`), its guards, and the README of 2026-12-25.
- PR #63 `9313fc2` (#37) — `blind` covers only the turn after an image; a resumed window no longer jumps.
- PR #65 `f404da6` (#64) — `examples.max_tokens` is 32,768.
- PR #67 `4eea55f` (#66) — protected models are exempt from the length cap before a read-only call.
- PR #69 `432a8a5` (#68) — every `mcp__*` call of Claude is context only.
- PR #71 `01d6011` (#70) — a shell command that writes a file is not a guessed path.

---

## Dataset selection, eval and teachers re-aimed at the developer's stated goal (2026-12-25, #32–#54)

**Goal as the developer stated it on 2026-12-25:** Claude's direct way of thinking and acting first (a short thought, then a tool call that returns real feedback); readable language like Gemini's in English and Thai, without slips into Chinese, a close second; coding is the main use. Base `Qwen4-35B-A3B` already recovers from failed tool calls: in the three sessions behind `docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md`, 22 of 26 failures were fixed within four steps. Its thinking sits before large writes and plans.

**Shipped (issue / PR, squash commit):**
- #32 / #34 `5559077` — merged examples that carry a template control tag are refused.
- #33 / #35 `60c9dca` — edit→verify and error→fix→verify loops are selected first within each slice.
- #42 / #43 `e791093` — CI runs `python -m pytest tests/ -q`; `.claude/t4.json` `"verify"` is armed.
- #36 / #44 `e4c6efd` — a test or build run that finds a failure is taught.
- #41 / #45 `70a5cac` — `examples.high_pass_share`: a per-slice bound on the pass that keeps every example with thinking.
- #47 / #48 `c70c95e` — the shipped config bounds **no** slice again (the `recovery: 0.5` of #41 cost 196 of 2,322 taught turns with thinking for 55 more loops); `manifest.selected` reports `thinking_turns` and `thinking_large_writes`.
- #49 / #50 `d77645a` — `max_session_share` `0.03` → `0.06`: taught turns with thinking 2,322 → 2,637 (Claude 1,300 → 1,498).
- #51 / #52 `d70df6c` — eval: 12 `build` tasks with room for 48,000 output tokens, and `first_action_thinking` / `first_write_thinking` on every tool task. `eval/judge.py` refuses a base run that has no `build` tasks.
- #53 / #54 `5bad54b` — `claude-fable-*` is a teacher, at tier weight `1.5`.

**Validated:** `python -m pytest tests/ -q` → `359 passed, 1 skipped` on `5bad54b`. The selection numbers come from a scratch build on the post-#36 pool (5,136 examples); `data/processed_r2g` has **not** been rebuilt. *(Replaced on 2026-12-26 by `data/processed_r2g_v2`; the session cap of `0.06` in this entry no longer shapes the set, see #80.)*

**Not done / gates:** `/simplify` and `/scrutinize` ran on none of #45, #48, #50, #52, #54. `/code-review` ran on #45 (after the commit that declared it) and #52; both found defects that were fixed before merge. The base model has not been measured on the `build` tasks.

---

## Docs corrected after the 2026-12-24 merge wave (2026-12-24, #29, `docs/29-fix-stale-docs`)

**Shipped:** `CLAUDE.md`, `docs/agents/{domain,workflow}.md`, `README.md`, `docs/OPEN-WORK-LEDGER.md` and two vault notes now match `main`. Corrections to the #27 entry below, which is left as written:
- Tests on `main`: `297 passed, 1 skipped` (the entry says 285).
- `edit_then_verify: 129` cannot be reproduced; the script that counted it is not in the repo. By the `_example_weight` rule in `scripts/03_filter_rebalance.py`, `processed_r2g` holds `51` edit→verify examples, `11` of them error→fix→verify.
- Of the `1,302` Claude `<think>` turns, `759` are translations (matched by `tool_call_id`) and `543` are Claude's own English.
- `processed_r2g` was built on the pre-merge branch: `rules_sha256` matches `configs/filter_rules.yaml` at `06902b5` (Han-only `cjk_regex`, before #21) and the manifest has no `inputs` (before #23).
- The "0 CJK/Hangul/Kana" claim used the pre-#21 range. With the #21 range, `3` assistant messages (`1` trained) contain NFD Hangul jamo inside a quoted Korean filename — not language leakage. `03` applies `cjk_regex` through `_breaks_policy` → `norm.has_cjk_leakage` (`scripts/03_filter_rebalance.py:525`), so a rebuild from `main` drops those windows and the counts shift.
- PRs #9–#26 merged into `main` on 2026-12-24 between 11:53 and 11:56 UTC (#28 into `feat/25-keep-clink-runs` at 11:52) with `0` reviews. The unreviewed range is `f577da2..4544746` (`main` before the wave → after it); the retroactive review is a ledger row.

**Validation:** `python -m pytest tests/ -q` → `297 passed, 1 skipped`. Counts re-run on `data/processed_r2g/{train,val}.jsonl` with the functions imported from `scripts/03_filter_rebalance.py`; reviewed by a Standards and a Spec sub-agent (PR #30).

---

## Multi-step targets, Claude thinking translation & reusable GE batch runner (2026-12-24, #27, `feat/27-multistep-planning-targets`)

**Shipped:**
- `configs/filter_rules.yaml` & `scripts/03_filter_rebalance.py`: recalibrated `slice_shares` (`tool: 0.45`, `recovery: 0.25`, `planning: 0.15`, `reasoning/trivial/language: 0.05` with `slice_min_examples: 300` on `trivial`/`language`), added ordered `edit->verify` (`4.0x`), `error->fix->verify` (`6.0x`), and multi-step (`2.0x`) boosts, enforced `max_single_step_share: 0.25` across `tool`/`recovery`/`planning`, and routed tool-free `gemini_enterprise` rows with `> planning_min_chars` thinking into `planning`.
- `scripts/05_translate_claude_thinking.py` + `tests/test_translate_claude_thinking.py`: export/ingest pipeline translating Claude's Thai `<think>` turns into terse, grounded first-person English with strict length/Thai/CJK/flattery validation; translated `2,211/2,211` turns (0 skipped) via Gemini Enterprise (`Gemini Neon`), rewriting `346` examples (`1,557` turns restored).
- `scripts/ge_batch_runner.py` + `tests/test_ge_batch_runner.py`: reusable, public-repo-safe multi-slot zero-LLM-token Gemini Enterprise batch collector via `browse` CLI (DOM-driven completion polling, refusal/Violation detection, rate-limit backoff, recursive binary split + stray-quote JSON recovery, resume, and `alerts.jsonl`).
- Updated outdated project docs (`README.md`, `docs/OPEN-WORK-LEDGER.md`, `Obsidian-MinosFT/Home.md`, `DONE.md`).

**Validation:** `python -m pytest tests/ -q` → `285 passed in 1.20s` (including 4 new rebalance tests, 3 translation tests, and 5 batch-runner tests). Rebuilt and audited `data/processed_r2g`: `1,536` examples (`1,379` train / `157` val), `8.68M` tokens, `examples_input.replaced: 437` (`0` invalid), `off_share: 0.30` (`high: 571`), `1,302` Claude English `<think>` turns, `edit_then_verify: 129`, `max_tokens: 16,384` (`0` over-cap), `max_session_tokens: 299,687` (≤ 300k PASS), `0` CJK/Hangul/Kana/Thai-in-think/non-Gemini-Thai-prose/flattery, single-step share `tool 11.4% / recovery 10.5% / planning 23.3%` (all ≤ 25% PASS).

---

## Evaluation reports the failure modes behind the eight criteria (2026-12-24, #16, `feat/13-filter-rebalance`)

**Shipped:** `eval/harness_eval.py` summary now reports the diagnostics from `docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md`: thinking chars before a read-only lookup (`inspection_thinking_median/p90/max/n`, with shell commands classified as lookup only when they clearly only read), total thinking-to-visible ratio, max single-turn thinking chars and output tokens (read from API `usage`), unverified completion claims, identical retries after a failed call, and Latin-extended characters in Thai replies. Commit `1f4d342`.

**Validation:** `python -m pytest -q` → 275 passed (11 new tests in `tests/test_harness_eval.py`; existing judge and multi-run mean tests still pass). On `data/processed_r2f/val.jsonl`, 165 of 416 trained turns have at least one inspection call. Not yet run against a Round 2 model; the base result is on issue #16.

---

## Merge keeps a small adapter change under Q8_0 rounding (2026-12-24, #12, `feat/12-q4-training-probe`)

**Shipped:** `train/merge_lora_gguf.py::round_q8` (`8ee54f5`) rounds merged weights stochastically instead of to the nearest Q8_0 step; nearest kept only 8–36% of the first trained adapter, stochastic keeps 99–100%. Non-Q8_0 tensors are refused; the merge report gains `change_kept`, `rounding_vs_change`, `noise_on_adapter_inputs`.

**Validation:** `tests/test_merge_lora_gguf.py` + `tests/test_chat_mask.py` → 15 passed with the uv Python that has `gguf`; new regression `test_a_change_smaller_than_the_rounding_step_survives` (`tests/test_merge_lora_gguf.py:65`). Fixture: nearest 34.6% kept, stochastic 101.0%. Full record: `docs/reports/2026-12-24-merge-rounding.md`.

---

## Redactor covers common credential formats (2026-12-22, #10, `fix/redactor-credential-formats`)

**Shipped:** wider credential, private key, URL password and personal email redaction in `scripts/02_redact_normalize.py`; tool arguments are redacted by field name and stay valid JSON; `--sanitize EXPORT --out FILE` cleans an export from another machine without touching the original.

**Validation:** `python -m pytest -q` → 84 passed. A separate security review reproduced 8 findings; the two false-positive cases for paths and identifiers with digits were left as they are, because hiding too much is the safe side. After regenerating both datasets, a separate scanner found no credential in the covered formats and no invalid tool arguments. Known limit: short plain-text passwords are not detected.

---

## Pre-4 Gemini as language-only data (2026-12-22, #8, `feat/gemini-pre4-language-only`)

**Shipped:** separate `language_only` records from standalone pre-4 Gemini answers, model names read from the `Model Selection` line, the Antigravity CLI store as an extra path, and Argon at the Neon tier. Decision: `docs/adr/0002-pre4-gemini-language-only.md`.

**Validation:** `python -m pytest -q` → 19 passed. On 392 local Antigravity files: 158 language-only records, 0 with tool calls or thinking, and Gemini 4 sessions 15 → 21.

---

## Claude dedup keeps every content block (2026-12-22, #6, `fix/6-claude-dedup-merge-blocks`)

**Shipped:** `normalize_claude_file` merges unseen blocks per `message.id` instead of replacing them, with a one-block-per-record regression test.

**Validation:** `python -m pytest -q` → 17 passed. All 647 local Claude files: parallel turns 0 → 3,521, thinking turns 2 → 2,226, 0 records with unpaired tool calls. Details: `docs/reports/bug-case-catalog.md` case 1.

---

## Active-tier T4 Project Bootstrap (2026-12-22, `t4-project-bootstrap`, working tree on `main`)

**Goal:** Install the complete T4 Active-tier operating layer for `Slow-Inc/MinosFT` (public) populated with MinosFT's real specification (`Qwen4-35B-A3B` LoRA SFT / Distillation Tool-first pipeline) so fresh agent sessions recover context from durable memory, follow consistent workflow/tracker conventions, and run under hooks, guards, and CI definitions.

**Shipped (uncommitted for developer inspection):**
- `README.md` — populated from the developer's MinosFT specification (`c:\Users\xenod\Downloads\code.md`).
- `.gitignore` — ignores `data/`, raw `*.jsonl`, model checkpoints/adapters, `.venv/`, `.env`, and Python/OS artifacts (per `README.md` §8).
- `CLAUDE.md` — updated visibility `(private)` → `(public)` and description to the real MinosFT pipeline; updated repo layout with planned `configs/`, `data/`, `scripts/`, `train/`, `eval/`; added `## data safety`, `## Agent skills`, and companion ecosystem verification (`matt pocock`, `superpowers`, `9arm`); kept `clink` marked not wired.
- `Obsidian-MinosFT/Home.md`, `docs/OPEN-WORK-LEDGER.md`, `DONE.md`, `docs/reports/survey-manifest/README.md` — initialized the T4 memory layer, including Track 1 (`README.md` §7 roadmap items as `🔴 UNTRACKED`) and Track 2 (bootstrap/CI follow-ups).
- `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/workflow.md`, `docs/agents/domain.md` — installed workflow/tracker/label/domain rules (including Component labels `data-pipeline`, `training`, `eval`, `infra`) and created the T4 GitHub label set on `Slow-Inc/MinosFT`.
- `docs/adr/README.md`, `docs/reports/README.md`, `docs/reports/system-impact-report.md`, `docs/reports/bug-case-catalog.md`, `docs/superpowers/plans/README.md`, `docs/superpowers/specs/README.md` — installed engineering records indexes and templates.
- `CONTEXT.md`, `UBIQUITOUS_LANGUAGE.md`, `PRODUCT.md`, `DESIGN.md` — created bilingual (`en` + full `th` mirror) domain/product docs grounded in the real MinosFT specification (recording no frontend UI in `DESIGN.md`).
- `.github/workflows/t4-verify.yml`, `.github/workflows/t4-e2e.yml` — cleared placeholders for `Slow-Inc/MinosFT`, `dist/`, and advisory start date `2026-12-22` (note: still Bun/Playwright template pending Python tooling selection).
- Local git config: enabled `git config core.hooksPath .githooks`.

**Validation:** Verified `.claude/hooks/`, `.claude/t4.json`, `.claude/settings.json` (`hooks` key), `core.hooksPath = .githooks`, GitHub labels on `Slow-Inc/MinosFT`, and zero leftover placeholder or sibling-project words across the repo. No Python code/tests exist yet.

**Report:** See `docs/OPEN-WORK-LEDGER.md` for deferred bootstrap follow-ups and untracked roadmap items.

**Next:** Developer reviews working tree; commit bootstrap, file bilingual GitHub issues for Track 1 roadmap items, swap CI workflows to Python once tooling is chosen, arm `"verify"`, and create `T4 main gate` ruleset after the first CI run.

---
