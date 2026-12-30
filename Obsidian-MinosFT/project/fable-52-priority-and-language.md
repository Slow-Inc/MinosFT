---
name: fable-52-priority-and-language
type: project
description: Revised teacher & language hierarchy (2026-12-25): Fable 5.2 is #1 in BOTH overall value and language (above Gemini 4); Opus 5.6 ties with Gemini 4 Neon/Carbon for language; Opus 5.5 / Sonnet 5.6 stay tool/thinking-only (no Thai prose).
---

# Revised Teacher & Language Priority Hierarchy (2026-12-25)

> **Current state (2026-12-26, after the Round 2g v2 build).** This note is the record of 2026-12-25; where it and the lines below differ, the lines below are current.
> - **"Keep-All" no longer means every example is kept.** Since #80 a tool-use example needs thinking and 0.3 taught characters per token, and a session keeps its best 10, for every model. Fable 5.2, Opus 5.6 and Opus 5.5 stay exempt from the per-prompt limit, the session share, the single-step cap, the length cap on thinking before a read-only call and `min_resumed_turns`.
> - **`examples.max_tokens` is 32,768** (PR #65), so the checks "verify … survive `max_tokens: 16,384`" below are done.
> - **The paraphrase-loop worry about `showThinkingSummaries` is settled** by #72 (a short thought counts as 1,000 characters).
> - **Thai in thinking:** in `data/processed_r2g_v2`, 352 of the 3,974 taught turns with thinking hold Thai (Fable 5.2 34, Opus 5.6 318). The figure "858 of 6,632" below is the first build of the day, before #80.
> - **Shares in `processed_r2g`:** measured again on 2026-12-26 from the folder on disk, `codex` is 692,289 tokens (7.9%) and `opencode` 62,387 (0.7%) of 8,757,280, so the "8.6%" below holds. The README table that says `codex` 573,421 (6.6%) is an earlier build of the same folder.
> - **The list "Pipeline Follow-ups" at the end is done and merged** (PRs #58, #63, #65, #67); the built set is described in `DONE.md` and the README.
> - **Language/support round 1 (2026-12-30, #151):** built 500 tool-free rows / 170,474 tokens (Gemini 4 385 / 137,382; Opus 5.6 115 / 33,092; Fable 5.2 0; Opus 5.5 0); row cap met, 0.5–0.7M token target not met (1.23%; full clean primary supply 368,269 tokens / 2.62%). **Fable Benchmark is NOT excluded from v5.2: the cleansed behavior selection keeps 59 Fable 5.2 rows / 1,240,890 tokens / 34 sessions; 0 applies only to language/support** (its 50 tool-session final reports = 41,324 tokens if used, but that breaks the tool-free rule). Opus 5.5 English direct pairs are all context-bound harness/work reports (Thai disallowed); Opus 5.6 pure tool-free prose is 11 sessions (4 selected after excluding 7 prompts already in behavior selection); Gemini 4 Antigravity Thai prose (215 direct pairs; 164 regex-screened) is reserve-only pending context/safety review. Sonnet 5.5 approved as supplemental Claude teacher for **behavior fill only**, not language. Details: [2026-12-30-v5.2-language-support-slice.md](../../docs/reports/2026-12-30-v5.2-language-support-slice.md).
> - **Report-style language pilot (2026-12-30, same day, #151):** language examples need no tool calls and teach frontier-style report/writing. Pilot **30 rows / 33,010 tokens** (Opus 5.6 20 / 20,394; Fable 5.2 10 / 12,616; 25 EN / 5 TH) built from benchmark final task reports in separate `data/analysis/audit_2026-12-28/v5_2/language_support_report_style_pilot/` (sha `6bcbffe2…`): 22 completion reports use a reporting prompt + curated verified notes (not the original build prompt), 8 creative deliverables use original prompts. QA clean; language/support total now 530 rows / 203,484 tokens (1.46%); token target still open; remaining eligible reports (~115 candidates) to expand. Report: [2026-12-30-v5.2-report-style-language-pilot.md](../../docs/reports/2026-12-30-v5.2-report-style-language-pilot.md).
> - **Report-style primary expansion (2026-12-30, same day, #151):** expanded to **91 rows / 92,916 tokens** (Opus 5.6 56 / 53,146; Fable 5.2 35 / 39,770; 76 EN / 15 TH) in `language_support_report_style_round1/` (sha `e94ecd5b…`); primary benchmark final-report pool 145 classes → 91 selected, 54 excluded; language/support total **591 rows / 263,390 tokens (1.89%)**. Remaining primary prose reserve 963 / 197,795 (all → 461,185 / 3.26%, still under 0.5M; short), so **quality > volume** — do not bulk-add. **Opus 5.5 fallback authorized only after primary exhausted; English only, label `language_source=opus55_fallback`, never Thai/behavior; clean supply is thin (17 reports ≥500 chars; ~10–22k tokens)**. New Gemini 4 Chat Web report/technical wave is the quality-preserving route to 0.5–0.7M. Report: [2026-12-30-v5.2-report-style-language-round1.md](../../docs/reports/2026-12-30-v5.2-report-style-language-round1.md).

> **Project Mission / Post-Training North Star:** MinosFT is **not** pre-training new knowledge — its mission is to **push `Qwen4-35B-A3B` to the absolute ceiling of its existing pre-training knowledge** (`56.8B` gross / `3B` active) through **pure behavioral Post-Training**: eliminating Qwen-family circular mental-simulation loops and AI-slop defaults, transferring **Claude `Opus 5.6` + `Fable 5.2`** design taste, 3D/library craft, and closed-loop test/visual self-verification, and speaking in **clear, natural `Fable 5.2 + Gemini 4` Thai/English prose** (SFT-first, then conditional Stage 2 DPO/ORPO to close any remaining gap against the base model's parameter ceiling).
>
> **Why Post-Training Is Co-Equal (or Higher-Leverage) for SWE:** Pre-training builds the knowledge library, but in real-world SWE & Frontend work, realized performance is dominated by **post-training execution habits** (disciplined CoT, tool-first evidence gathering, error recovery, restraint, and design taste). `Qwen4-35B-A3B` hits the **Goldilocks size** (enough knowledge for real production work, yet light enough for consumer PCs at 3B active); its bottleneck is **not** missing knowledge, but **how it selects and deploys its pre-trained knowledge** (poor layout/color taste, low token efficiency from circular overthinking, and weak verification habits)—all of which are directly fixable via Post-Training. This explains why Anthropic's heavy post-training focus yields top-tier SWE discipline & taste (even when older Claude Thai prose sounded stiff, later refined in `Fable 5.2` and `Opus 5.6`), and why open-weight models trained with outcome-only RLVR/GRPO suffer from single-turn mental-simulation overthinking despite strong pre-training.

## Developer Decision

### 1. Language / Prose Quality Ranking (Thai + English — language quality only, not Adaptive Thinking Tier)

| Tier | Models | Rationale |
|---|---|---|
| **Tier 1 (#1 — above Gemini 4)** | **`Fable 5.2` (`claude-fable-5-2`)** | Clearest, most direct answers; no sycophancy / overly-rosy framing, yet natural and not stiff like older Opus. |
| **Tier 2 (tied)** | **`Opus 5.6`** ≈ **`Gemini 4 Neon`** / **`Gemini 4 Carbon`** *(prose/trivial; Carbon thinking still planning-only)* | Opus 5.6 writes clearly on par with Gemini 4 Neon/Carbon; admit Opus 5.6 prose alongside Gemini 4. |
| **Tier 3** | **`Gemini 4 Helium`** > **`Gemini 4 Hydrogen`** | Secondary Gemini 4 language coverage. |
| **Excluded from Thai prose** | **`Opus 5.5`**, **`Sonnet 5.6`**, older Claude, `codex`, `opencode` | Keep for `<think>`, tool calling, and error recovery only; keep Thai prose excluded. |

**Thai in `<think>` (developer, 2026-12-26):** thinking of `Fable 5.2` and `Opus 5.6` that holds Thai passes in full and is taught as written (#72). A stored English translation for such a turn is not applied (`05_translate_claude_thinking.py apply`, #78). `Opus 5.5` / `Sonnet` Thai thinking is still blanked by `03` and replaced by its translation before `03`. The old audit gate "Thai in `<think>` = 0" no longer holds: in the 2026-12-26 build, 858 of 6,632 taught turns with thinking hold Thai, 443 of them mostly Thai. No document gives a separate reason for the rule on thinking; it came from `_clean()` reusing the Thai-prose rule of ADR 0001.

### 2. Historical: Adaptive Reasoning 3-Tier Teacher Role Mapping (superseded in part 2026-12-29)

> **SUPERSEDED IN PART (2026-12-29) — see [Adaptive Thinking Tier Policy](../../docs/research/adaptive-thinking-tier-policy.md):** model is **no longer fixed to a Tier**. Tier is task-demand **T0–T3 per assistant turn** (task + prompt + context); **effort is a ceiling/trigger**, so easy tasks stay short even at High/xHigh. Fable 5.2 = High; Opus 5.6 = High/xHigh; Opus 5.5 = mostly Medium + occasional High; all may appear across Tiers. The table below is historical collection/role evidence, not current routing policy.

| Tier | Role | Primary Teachers | Why (measured on disk) |
|---|---|---|---|
| **Tier 1 (Trivial / short Q&A)** | `<think>` empty or `< 50c` | `Gemini 4 Neon / Carbon` (trivial), `Fable 5.2` short replies | Zero overthinking on simple queries. |
| **Tier 2 (Daily routine tool calls & Error Recovery)** | Fast, balanced `<think>` (`100–600c`), high parallel, real error fixes | **`Opus 5.6`** (`med 137c`, `0` read-only bloat, `34.2%` parallel) + **`Opus 5.5`** (`med 164c`, `512` error-recovery cases) + `Fable 5.2` follow-up debug turns | Daily workhorse speed & crisp tool discipline. |
| **Tier 3A (Frontend, Modern UX/UI, 3D Interactive & Creative Libraries — PRIMARY)** | Agency/Awwwards-grade visual taste, bespoke typography, 3D modeling/R3F/GSAP/Framer/Radix, multi-angle visual critique-and-fix | **`Opus 5.6`** (`High` / **`xHigh`** — **PRIMARY Frontend Design teacher**, Keep-All: `o01`–`o35` + `a01`–`a14`) | Confirmed superior visual polish, font embedding, ARIA depth (`64` vs `24` on `o02` vs `f02`), and `xHigh` frontend craft. |
| **Tier 3B (Backend, Systems, Algorithms & Deep Architecture)** | Deep, non-circular progressive design (`self_check = 0.11/1k`), high parallel (`71.4%`), automated tests | **`Fable 5.2`** (High mode — **PRIMARY Backend/Systems/Architecture teacher**, Keep-All) + `Gemini 4 Neon / Carbon` progressive planning (`65` Enterprise rows) | Hard architecture/systems design taste without Qwen4's circular loops. |

### 3. Retention Constraint for Fable 5.2 High Mode

- Fable 5.2 is intentionally run in **High** reasoning mode. Do not downgrade effort or drop long High-mode turns.
- **Two pipeline traps measured on `f01`–`f15`:**
  1. `showThinkingSummaries` emits sequential short summary paragraphs whose adjacent overlap reaches `max_para_jaccard = 0.55–0.73` even when `self_check = 0.00/1k` (zero circularity) — this will falsely trip `03_filter_rebalance.py`'s `paraphrase loop (Jaccard >= 0.45)` filter unless exempted/adjusted for Fable 5.2.
  2. `examples.max_tokens` (`16,384`) can drop Fable 5.2's big design+Write turns (`30k–52k` think + `30k–88k` Write; `Voxel Pangoda 1` `69.9k` think). Verify Fable 5.2 retention before rebuilding `processed_r2g`.

### 4. Drop GPT (`codex` + `opencode`) Completely (2026-12-25)

- **Decision:** Exclude all GPT sources (`codex`, `opencode`, `gpt-*`) from training so the entire dataset is **100% Claude + Gemini 4**.
- **Rationale:** In `processed_r2g`, `codex` (692k tok / 51 ex) + `opencode` (62k tok / 5 ex) were only 8.6% of tokens with almost zero readable `<think>` (`0` in codex, `10` in opencode), inflating `off_share` and mixing GPT's overly cautious tool style into a Claude+Gemini policy. With 42+ Fable 5.2 Benchmark tasks and Opus 5.6 runs, `tool`/`recovery` pools have ample headroom.

### 5. `Qwen4-35B-A3B` Base Capability, SFT-First Strategy & Expanded Frontend Target (`25` Tasks)

- **Base Model Profile (`Qwen4-35B-A3B`):**
  - Architecture: ~`56.8B` gross (`35B` MoE core + `20B` sparse N-gram/Engram table + `2B` MTP head), `3B` active/token, hybrid Gated DeltaNet + Qwen Sparse Attention (QSA), native `1M` context, native Vision-Language.
  - Published Benchmarks: **DeepSWE v1.1 `61.8`**, **LiveCodeBench `65–82%`**, **GPQA Diamond `~86.9%`**, **MMMU-Pro `~76.0%`**, **WebDev Arena `~1564–1565 Elo`** (model card explicitly highlights frontend/UI/UX & 3D web design; provenance: vendor-reported, see [benchmark evidence note](../../docs/research/2026-12-30-behavior-bottleneck-benchmark-evidence.md)).
  - **Implication for Post-Training:** Base intelligence & coding/visual knowledge are already strong; the real bottleneck observed locally is **behavioral policy** (circular 60k–137k mental-simulation loops, tool hesitation, stiff/leaked language, and generic AI-template UI priors). Behavioral LoRA SFT therefore has high leverage to unlock Claude-grade workflow + design taste without needing pre-training knowledge injection.
- **Loop Strategy (SFT-First, Conditional Stage 2 DPO/ORPO):**
  - Run **Round 2g LoRA SFT** first and evaluate A/B against base `Qwen4-35B-A3B` across all 8 criteria (`#16`).
  - Only run **Stage 2 DPO/ORPO** (`chosen`: Fable/Opus direct thinking, `rejected`: base Qwen4 circular loops) if eval shows workflow/language/taste pass while circular loops still persist on hard tasks.
- **Expanded Frontend, Modern Design & 3D Interactive Collection (`35` Opus 5.6 Tasks, `o01`–`o35`):**
  - Target raised to **`35` `pure-claude` interactive `Opus 5.6` tasks** (`o01`–`o05` on `High`, **`o06`–`o35` on `xHigh`**) in `D:\Github\Opus 5.6\Frontend-Benchmark\` — adding a dedicated **10-task Procedural 3D Interactive & Modeling pack (`o26`–`o35`)** after inspecting base `Qwen4-35B-A3B`'s `Deepseek Harness\Frontend\src\three\Headphones.tsx` (which had disconnected floating ear-cup joints, primitive-stack geometry, and zero multi-angle visual checks):
  - **Keep-All Policy for `Opus 5.6` (same protected status as `Fable 5.2`):** Keep **100% of useful `Opus 5.6` sessions and turns** (`claude-opus-5-6*`) intact without dropping them to per-session caps, slice caps, or paraphrase gates — only strip genuinely useless artifacts (empty/aborted sessions, giant `base64` image blobs, redacted secrets, CJK leakage). On rebuild, verify whether any single `xHigh` turn exceeds `max_tokens: 16,384` and raise the limit (up to 24k–32k within A100 VRAM) rather than dropping turns. **2026-12-26 (#73, #74):** the developer added `Opus 5.5` to Keep-All (its Thai prose stays out), and a turn with CJK leakage is now kept as untaught context. **2026-12-26 (#80):** Keep-All no longer means every example. The developer asked for a small set of the highest quality, so every model, protected ones included, keeps at most 10 tool-use examples per session (the ones that teach most for their size), and `max_tokens` is 32,768.
    - **Coverage (`8` Landing Pages · `14` 3D Interactive/Procedural Modeling & Spatial · `4` Dashboards · `4` Productivity/AI/Docs · `5` E-Commerce/Booking/Mobile; `28` EN + `7` TH; `20` single-file + `15` multi-file Vite+React+TS+Tailwind/R3F):**
    - `o01`–`o05` (done, `5/35`): Single-file Editorial Architecture Landing, Fintech Dashboard, Industrial Audio Configurator, Design System Workbench, Multi-Step Billing Checkout (`77` turns, `60` `<think>`, `~46%` parallel, `0` purple AI-slop).
    - `o06`–`o11`: Single-file DevTools/AI SaaS Landing (Precision Dark), Conference Landing (Swiss Poster/Neo-Brutalist), 3D Product Viewer, 3D WebGL Agency Hero, 3D Global Latency Globe, Spatial Node-Graph Editor.
    - `o12`–`o15`: Single-file Thai UX/UI (`4` TH: Cinema Seat Booking, Specialty Coffee Landing, Dark Portfolio Tracker, Linear Team Calendar).
    - `o16`–`o25`: Multi-file Production Vite + React + TypeScript + Tailwind / Three.js (`7` EN + `3` TH: Observability Command Center, Stripe/Mintlify Developer Docs Portal, Minimalist Apparel Storefront, Claude/v0 AI Split-Pane Artifact Studio, Kanban Board, 3D Lounge Chair Configurator, Mobile-First FinTech Wallet, Thai Condo BTS/MRT Map, Thai Boutique Hotel Landing+Booking, Thai SaaS/Studio Landing Page).
    - `o26`–`o35`: **3D Interactive & Procedural 3D Modeling Pack (`10` tasks, `xHigh`, mandatory 4-angle joint/clipping visual verification):** R3F Scroll-Choreographed Headphones & Exploded View, Vintage Rangefinder Camera & Exploded Lens, Custom 65% Mechanical Keyboard + Coiled Cable, Architectural Glass Pavilion + Dynamic Sun, Isometric Developer Desk Diorama (Day/Night), 6-Axis Articulated Robot Arm Simulator, Autonomous Quadcopter Drone & Telemetry, Procedural Bonsai Glass Terrarium, Topographic Terrain + Contour Shader, R3F Scroll-Telling Luxury Mechanical Watch Landing Page.
- **Awwwards & Production Frontend Library Mastery Pack (`14` Opus 5.6 `xHigh` tasks, `a01`–`a14` in `D:\Github\Opus 5.6\Awwwards-Benchmark\`):**
  - `a01`–`a08`: 8 curated Creative Developer prompts from `ohmiler/awesome-frontend-prompts` (`02-forma`, `03-orbital`, `04-brut`, `05-aether`, `06-velocity`, `08-frequency`, `09-strata`, `10-synapse`) covering `GSAP ScrollTrigger/ScrollTo`, `Matter.js`, `WebGL Fluid`, `D3.js`, `Web Audio`, and `R3F`.
  - **Holdout Eval (NEVER train on):** `ohmiler/01-void` (matches Base `Qwen4`'s existing output in `Deepseek Harness\Frontend`) and `ohmiler/07-nocturne` — reserved strictly for fair before/after A/B evaluation.
  - `a09`–`a14`: 6 Production Library Mastery prompts covering `Framer Motion + Lenis`, `Radix UI + TanStack Table + Recharts + cmdk`, `React Flow (@xyflow/react) + Zustand`, `R3F + @react-three/postprocessing`, `React Hook Form + Zod + Sonner (TH)`, and `PixiJS + GSAP + Web Audio`.
- **One-Liner High-Agency / Underspecified CoT Self-Briefing Pack (`20` Opus 5.6 `xHigh` tasks, `u01`–`u20` in `D:\Github\Opus 5.6\Underspecified-Benchmark\`):**
  - **Why:** Real users rarely write 2,000-char specs — they say *"ใส่เต็มเลยเอาให้ประทับใจ"* / *"Go all out"*. Training only on detailed prompts causes Spec-Dependency where small models freeze or fall back to AI-slop on short prompts.
  - **Design:** `10` TH + `10` EN (`6` Landing Pages, `6` 3D Interactive, `5` Web Apps, `3` Micro-Games/Visual Toys) with **zero colors, fonts, layouts, or libraries specified**, forcing `Opus 5.6` `xHigh` to autonomously design palette, typography, scale, stack, micro-interactions, and visual checks inside `<think>` (CoT).
- **Non-Coding Creativity Collection from Claude (`Fable 5.2` / `Opus 5.6`, `30` TH+EN tasks — `c01`–`c30`):**
  - Gap identified (2026-12-25): Claude logs on disk cover coding/architecture/design creativity well, but contain almost zero open-ended non-coding creativity (product ideation, brainstorming, storytelling, brand copywriting, creative strategy in TH+EN).
  - Decision: Created `30` isolated folders (`c01`–`c30`, `15` TH + `15` EN across 6 creative pillars) in `D:\Github\Claude-Creativity-Benchmark\` to run on `Fable 5.2` / `Opus 5.6` (`pure-claude` interactive) before final Round 2g rebuild so non-coding creative style also reflects Claude's clarity and originality (zero cliché/flattery).

### 6. Target Open-Weight Failure Modes Fixed by MinosFT Post-Training

| Open-Weight / Local Model Failure Mode | Post-Training Fix in MinosFT Dataset |
|---|---|
| **Circular Overthinking & Single-Turn Mental Simulation** (`61k–137k` chars before writes, `2k–13k` before `grep`) | Task-demand adaptive thinking **T0–T3 per turn**; effort is a ceiling/trigger; easy tasks stay short even at High/xHigh; forward-only, no loops (2026-12-29 [Adaptive Thinking Tier Policy](../../docs/research/adaptive-thinking-tier-policy.md)) + drop `qwen4-self` |
| **AI-Slop UI & Generic Landing Page Priors** | `Opus 5.6` `xHigh` Keep-All (`o01`–`o35` + `a01`–`a14` across 7 aesthetics & modern libs) |
| **Disconnected Procedural 3D Primitives** | `o26`–`o35` (`ExtrudeGeometry` bevel, `TubeGeometry`/`CatmullRomCurve3`, hierarchical joints + mandatory 4-angle visual checks) |
| **Spec-Dependency on Short Prompts** (freezes or outputs slop on *"ใส่เต็มเลยเอาให้ประทับใจ"*) | `u01`–`u20` One-Liner High-Agency pack (`Opus 5.6` `xHigh` autonomous CoT self-briefing with Claude restraint) |
| **Multi-Phase Drift / Babysitting / Instruction Attenuation** | Long autonomous `pure-claude` multi-turn trajectories (10–25+ turns) + real repo logs |
| **Default Collapse** (one rigid layout/length/tone for everything) | `Gemini 4 Neon` v2 (`xs/s/m/l`, 0 fixed labels) + diverse 7-aesthetic Frontend + 6-pillar `c01`–`c30` Creativity |
| **Sycophancy & Flattery** | `Fable 5.2` + `Opus 5.6` direct honesty + strict flattery filter (`FLATTERY_RE`) |
| **Speculative API / Flag Confabulation** | `a01`–`a14` modern libraries + teacher habit of checking `--help`/source/tests before claiming |
| **Whole-File Rewrites & Unverified Claims** | Surgical `Edit` diffs from `Opus 5.5`/`5.6`/`Fable 5.2` + `write → build/test → visual check → fix` loops |
| **Repeated Failed Tool Calls** | Filtered out in `03_filter_rebalance.py` + `error_fix_verify` loops prioritized |
| **Weak Code Review / Non-Critical Praise** | Covered by `187` real `/code-review`, `/scrutinize`, and `/security-review` sessions (`Opus 5.5` `162` + `Opus 5.6` `25`) |
| **CJK Leakage & Stiff Textbook Thai** | Strict Han/Hangul/Kana gate + `Fable 5.2` / `Opus 5.6` / `Gemini 4` prose + `2,211` translated Claude Thai `<think>` turns |

*(Two hard base-model ceilings that Post-Training cannot invent—only compensate for via habits: (1) post-cutoff API facts → compensated by checking `--help`/docs first; (2) 3B-active 1-shot spatial/architectural capacity → compensated by closed-loop test & multi-angle visual self-correction.)*

### 7. Future Stage (Round 3 — Optional): Multimodal VLM LoRA for Visual Critique Taste
- **Why deferred from Round 2g:** Round 2g is Text-Only SFT (images stripped to `[cleared]` and immediate post-image turns marked `blind` / `train: false` to prevent visual hallucination). Round 2g still teaches the *habit* of taking screenshots and inspecting them, while leaving `Qwen4-35B-A3B-VL`'s native Vision Encoder (`MMMU-Pro ~76%`) intact.
- **How to unlock later (zero re-collection):** Pair the real desktop/mobile/4-angle screenshots already saved inside `u01`–`u20`, `a01`–`a14`, and `o01`–`o35` with `Opus 5.6` `xHigh`'s exact post-image visual critique + CSS/3D fix turns to train a dedicated Multimodal VLM LoRA pass.

## Pipeline Follow-ups (for `configs/filter_rules.yaml` / `03_filter_rebalance.py`)

- **Done (in working tree, `361 passed`):** Disabled `codex` and `opencode` (`enabled: false`, `gpt-*` in `global_model_denylist`), updated Claude weights to **`claude-fable-*` = `2.0` and `claude-opus-5-6*` = `2.0` (co-Tier 1, Keep-All)** > `Opus 5.5` / `Sonnet 5.6` (`1.0`) — backed by Dec 2026 benchmarks (`Opus 5.6`: FrontierCode 2.0 `57.6%` vs `Fable 5.2` `49.1%`, Terminal-Bench 4.1 `73.0%` vs `66.2%`, AA Intelligence Index `65` vs `62`; `Opus 5.5`: `89.9%` SWE-bench Pro / `93.9%` Multilingual with `317` debug sessions + `111` `Opus 5.6` debug sessions already in pool).
- **Done (in working tree):** Model-level `language_policy.thai_prose_allowed_models: ["claude-fable-*", "claude-opus-5-6*"]`, Fable/Opus `showThinkingSummaries` paraphrase fix, and `#40` `max_examples_per_prompt: 5`.
- **On next rebuild:** Verify `Fable 5.2` High and `Opus 5.6` `xHigh` turns survive `max_tokens` and per-session caps (Keep-All protected).
