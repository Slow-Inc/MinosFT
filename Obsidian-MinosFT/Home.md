# MinosFT — Team Memory (Map of Content)

> Read this index first each session; open only the linked notes the current task touches.
> One note = one memory. Unresolved `[[links]]` = memories worth writing.

## feedback — how agents should work here
_(none recorded yet — add a note when a working preference or correction comes up)_

## project — ongoing goals / constraints not derivable from the code
- [[project/sharp-progressive-reasoning]] — North star for `<think>`: sharp, direct tool-first reasoning with real tool feedback; **no flat length cap** (keep progressive long planning, cut only unnecessary/bloated pre-lookup thinking and circular loops).
- [[project/dataset-quality-over-volume-2026-12-24]] — After the data-loss funnel: translate Claude's Thai thinking (72% blanked) via Gemini Enterprise; keep clink runs as subagent data (reversed, #25); goal: Claude-sharp thinking, Gemini-readable language; keep 3% session cap for coverage; never raise `max_off_share` for volume.
- [[project/gemini-carbon-planning-only]] — Gemini Carbon thinking = multi-step planning only (it thinks long even on "สวัสดี"); its visible Thai prose with thinking stripped is fine as language data; Enterprise only, never generated in Antigravity.

## reference — pointers to external resources (URLs, dashboards, tickets)
- `docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md` — Evidence-backed diagnosis of base `Qwen4-35B-A3B` on Deepseek Harness (`Japanese Voxel 2`, `Voxel Pangoda 2`, `Voxel Pangoda 3`) with verbatim quotes, token/char counts, and metric blind spots.
- `scripts/ge_batch_runner.py` — Reusable multi-slot zero-LLM-token Gemini Enterprise batch runner (`browse` CLI + `snapshot({interactive:true})` + `ref(...)`, DOM-driven polling, refusal/Violation detection, rate-limit backoff, optional recursive binary split); pass `--url` or `GEMINI_ENTERPRISE_URL` so no personal URLs enter the repo.

## user — who the developer is (role, preferences)
_(none recorded yet — add a note capturing stable developer preferences)_

## concept — compiled topic hubs (a retrieval index over notes/ADRs/reports, not a new fact source)
_(none recorded yet — add a hub note once a topic spans multiple notes, ADRs, or reports)_
