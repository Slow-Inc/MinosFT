# MinosFT — Team Memory (Map of Content)

> Read this index first each session; open only the linked notes the current task touches.
> One note = one memory. Unresolved `[[links]]` = memories worth writing.

## feedback — how agents should work here
- **NEVER run Claude benchmark / data-collection sessions inside the `MinosFT` repo directory** (e.g. `MinosFT/data/...`). Always place benchmark folders in a **separate standalone directory outside the repo** (e.g. `<workspace>/benchmarks/<pack>`) so `MinosFT/CLAUDE.md` is not auto-loaded into unrelated problem-solving sessions and cannot trigger `[reasoning_extraction]` false positives.

- [[feedback/paid-gpu-run-rules]] — **2026-12-27, #100:** rules from the mistakes of the Round 2g run: `--max-steps 2` measures `torch.compile` and not speed (never quote hours or cost from it), read a stack before changing anything on a paid machine, stop a process by its PID over SSH, probe on every new machine

## project — ongoing goals / constraints not derivable from the code
- [[project/fable-52-priority-and-language]] — Revised teacher & language hierarchy (2026-12-25, **Claude + Gemini 4 only; GPT/`codex`/`opencode` dropped**): **`Fable 5.2` = `Opus 5.6` (co-Tier 1, weight `2.0`, protected; since #80 under the limit of 10 tool-use examples per session like every model)** — `Opus 5.6` leads FrontierCode 2.0 (`57.6%` vs `49.1%`), Terminal-Bench 4.1 (`73.0%` vs `66.2%`), and is **PRIMARY Frontend Design / 3D / Libraries** (`o01`–`o35` + `a01`–`a14`, `xHigh`); `Fable 5.2` is **#1 Language (above Gemini 4)** + Deep Architecture (High); **`Opus 5.5`** (`89.9%` SWE-bench Pro, `317` debug sessions) = Tier 2 Error Recovery (no Thai prose); Non-coding Creativity (`c01`–`c30`, `Fable 5.2`/`Opus 5.6`). Also records **`Qwen4-35B-A3B` base benchmarks** (56.8B gross / 3B active, DeepSWE `61.8`, GPQA `~86.9%`, WebDev Arena `~1565 Elo`) and **SFT-first / conditional Stage 2 DPO** strategy.
- [[project/sharp-progressive-reasoning]] — North star for `<think>`: sharp, direct tool-first reasoning with real tool feedback; **no flat length cap** (keep progressive long planning, cut only unnecessary/bloated pre-lookup thinking and circular loops).
- [[project/dataset-quality-over-volume-2026-12-24]] — After the data-loss funnel: translate Claude's Thai thinking (72% blanked) via Gemini Enterprise; keep clink runs as subagent data (reversed, #25); goal: Claude-sharp thinking, Gemini-readable language; keep 3% session cap for coverage; never raise `max_off_share` for volume.
- [[project/thinking-from-claude-only]] — **2026-12-26, #86:** thinking is taught from Claude models only; Gemini 4 is language data (prose without tools, no thinking); the Gemini-written translations of Opus 5.5 / Sonnet thinking stay; training moves to RunPod and nothing is rented before the set is final.
- [[project/gemini-carbon-planning-only]] — **Superseded in part 2026-12-26 (#86): Carbon's thinking is no longer taught.** Was: Gemini Carbon thinking = multi-step planning only (it thinks long even on "สวัสดี"); its visible Thai prose with thinking stripped is fine as language data; Enterprise only, never generated in Antigravity.
- [[project/qwen4-efficiency-dataset-policy]] — **2026-12-28:** the v5 dataset policy for Qwen4's token spraying and circular thinking: rewrite-only teaching for summarised teachers (Opus 5.6 / Fable 5.2), routine read-only thinking budget (1200 chars in `03`, 700/1000 in the Tier-1 gate for new rewrites), no empty `<think></think>` in thinking-mode context (fill non-taught gaps with a minimal action-grounded line; `check_dataset --forbid-empty-thinking`), concise thinking taught at `high`, and decide-and-act prompts/Judge.

## reference — pointers to external resources (URLs, dashboards, tickets)
- `docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md` — Evidence-backed diagnosis of base `Qwen4-35B-A3B` on Deepseek Harness (`Japanese Voxel 2`, `Voxel Pangoda 2`, `Voxel Pangoda 3`) with verbatim quotes, token/char counts, and metric blind spots.
- `docs/reports/2026-12-28-qwen4-behavior-dataset-adjustment.md` — the in-folder Qwen4 DSH audit (10 sessions / 661 steps), Claude-log baseline, verified external evidence, and the adjusted `data/processed_r2g_v5` build with its before/after metrics.
- `docs/research/2026-12-28-qwen4-efficient-behavior-evidence.md` — primary-source claim verdicts for Qwen4-35B (architecture, vLLM #72149 empty-think mechanism, Thai leakage attributions, merge/vision traps) and paper-backed dataset implications.

## user — who the developer is (role, preferences)
_(none recorded yet — add a note capturing stable developer preferences)_

## concept — compiled topic hubs (a retrieval index over notes/ADRs/reports, not a new fact source)
_(none recorded yet — add a hub note once a topic spans multiple notes, ADRs, or reports)_
