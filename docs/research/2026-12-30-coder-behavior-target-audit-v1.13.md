# Coder behavior target audit v1.13 — B44 subagent usage, delegation & handback integration

**Rubric ID:** `coder-behavior-rubric-v1.13-2026-12-30`

**Status:** FROZEN for targeted-fill round 1 (2026-12-30). This addendum extends the frozen v1.12 rubric (`coder-behavior-rubric-v1.12-2026-12-30`) with parent **B44** and five extension clauses. B1–B43, their floors, routes and extension evidence rules are unchanged; v1.12 remains the historical baseline and its audit document is not edited. This addendum is the canonical source for B44 until a later rubric version replaces it.

**Relationship to v1.12:** v1.12 has 43 parents and 65 extension subtags. v1.13 adds one parent (B44) and five B44 extensions, for **44 parents and 70 extension subtags**. The B44 floor is **12 selected real-project main-agent rows** (plan target 12–15); B1–B43 floors are unchanged. The B44 target is defined in the v5.2 plan §2.12 and §4.5.

## 1. B44 parent — Subagent usage, delegation & handback integration

**Behavior.** The main agent decides whether delegation is appropriate, writes a self-contained brief (goal, paths/context, constraints and authority boundaries, expected output contract, stop conditions), invokes one or more independent/parallel subagents, consumes and validates the returned handback evidence, integrates the result, verifies it, and retains ownership of the final answer and all commits, pushes, merges and irreversible actions. The behavior is harness-agnostic at evaluation time; the observed 2026-12-30 raw corpus uses main-agent `Agent` / `Workflow` invocations and `SubagentHandback`/agent-message results.

**Positive evidence (all required for a B44 primary row):**

1. The row is a real-project, main-agent window: a developer task or continuation is owned by the main agent, not a worker/subagent prompt or a workflow-harness computed-task row.
2. The main agent issues at least one delegation invocation (for example `Agent`, `Workflow`, or an equivalent target-harness delegation) with a task-specific brief, and the invocation is in a trainable assistant turn or is part of the taught turn sequence.
3. A handback/result for delegated work is present in the window (agent-message, task-notification result, or foreground result) and the main agent reads/validates it; follow-up when the handback is incomplete is positive.
4. The main agent integrates or verifies the result (diff/read/edit, focused test/check, conflict resolution, or equivalent) and keeps ownership of the final report and any commit/push/merge authority.
5. The window is self-contained enough to teach the decision: the task, brief and handback/integration evidence are visible without relying on hidden messages outside the window.

**Negative / do not count as B44:** worker-only `SubagentHandback` or worker-brief logs (even when the worker request mentions Agent/Workflow); benchmark sessions; review-only rows; delegation with no visible handback or integration; parallel spam with no task-relevant brief; delegating irreversible actions or authority to a worker; a bare tool call at the window edge with no handback evidence; rows whose only "delegation" is a user instruction to spawn subagents without evidence that the main agent wrote the brief and integrated the result. Worker-handback rows remain labelled `worker_handback` and may stay in the selection for their other behaviors, but they cannot be B44 positives.

**Tool vocabulary / eval.** The target is behavior, not a single harness API. A deployment adapter may expose a different subagent tool name; training is not forced through a DSH-only tool-catalog gate. The main-agent `Agent`/`Workflow` rows are positives because they show the behavior; `SendMessage` alone is not a new delegation target.

## 2. B44 extension clauses

Extensions count under the B44 parent; none has a separate quota floor. A row may carry only the extensions it actually evidences.

| Tag | Clause | Positive evidence | Reject / do not count |
|---|---|---|---|
| `B44.brief` | Self-contained brief before delegation | Delegation arguments include goal, relevant paths/context, constraints or authority boundaries, output contract and stop conditions; worker can act without guessing. | "Check this" / one-line prompt with no scope; hidden context that worker cannot know; brief only in another session outside the window. |
| `B44.delegate` | Appropriate delegation, granularity and parallelism | Main agent chooses a bounded, independent/parallelizable or context-isolated task, with sensible worker count and no unnecessary delegation; delegation decision is evidenced. | Unnecessary delegation of trivial/reversible work; unbounded fan-out; duplicated work; delegation of final authority or irreversible actions. |
| `B44.handback` | Consume and validate handback | Main agent reads the handback, checks claims/files/evidence against the task, detects gaps/caveats and follows up or records uncertainty when incomplete. | Blindly repeating the worker's report; treating worker claims as user authority; no handback present; handback ignored. |
| `B44.integrate` | Integrate, verify and retain ownership | Main agent integrates the returned change into its own tree, runs focused verification, reviews the diff/result and retains final answer/commit/push/merge ownership. | Integrating unverified worker changes; transferring ownership; main agent disappears from the window; false "done" without checking. |
| `B44.stop` | Bounded worker retries/timeouts and stop/ask | Main agent bounds redundant worker attempts, stops/asks/re-scopes on unsafe, blocked, ambiguous or repeatedly failing work, and reports residue. | Infinite retry/fan-out loop; continuing an unsafe/unauthorized delegation; stopping without reporting; no evidence of a boundary. |

## 3. Route, role lane and coverage rules

- **Role lanes:** `main_agent`, `worker_handback`, `worker_brief`, `worker_area`, `review_only_worker`, `unknown`. B44 and all B44 extensions are valid only on `main_agent` rows. `worker_handback` (worker rows with `SubagentHandback` tool calls), worker brief/area prompts, review-only workers and unknown lanes must not carry B44.
- **Route:** B44 is forbidden for benchmark sessions and review-only rows. Real-project main-agent rows only. B1–B43 keep their v1.12 benchmark/review gates.
- **Coverage:** parent `B44` floor **12** selected rows; plan target **12–15**. Worker handback rows are labelled separately and do not count toward B44. If fewer than 12 quality main-agent rows exist in the existing raw, record the shortfall rather than padding with worker/benchmark rows.
- **Evidence and audit:** every B44 row must carry `behavior_tags`, `primary_behavior`, `evidence_spans`, `role_lane`, and a `keep_reason`. B44 primary rows must be main-agent rows with actual delegation plus handback/integration evidence; extension tags require their own clause evidence in the window. Manual audit of the B44 batch remains required before the final dataset/server gate.
- **No change to B1–B43:** their tags, primary validation, extension catalog (65 subtags), floors and benchmark restrictions are carried forward verbatim from v1.12. v1.13 is the rubric selected for targeted-fill round 1; a full reannotation/re-curation and final build remain pending.

## 4. Freeze history

- v1.12 remains the historical baseline (`coder-behavior-rubric-v1.12-2026-12-30`), frozen for B1–B43.
- v1.13 adds B44 + five extensions and the role-lane gate; frozen before targeted-fill round 1 is built. No mid-round changes.
