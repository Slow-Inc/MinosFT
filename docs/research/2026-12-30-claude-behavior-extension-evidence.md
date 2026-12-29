# Claude Behavior-Evidence Check: Stop-Loss, Test Integrity, Minimal Diff, Workspace Hygiene, Evidence Pushback (2026-12-30)

> **Status:** Read-only evidence check for rubric v1.12 (`coder-behavior-rubric-v1.12-2026-12-30`); no new raw collection, paid API, GPU, or model test.
> **Question:** the developer proposed four additional behavior guardrails and said “Claude probably already has them all — check before adding.” Which are already covered by existing B targets/extensions, which have Claude evidence, and which need explicit clauses?
> **Short answer:** Claude has **partial-to-strong evidence for all four**, but existing coverage is uneven: workspace hygiene is already substantially covered by `B22.clean`; stop-loss, test integrity, minimal diff, and evidence-based pushback need explicit extension clauses. v1.12 therefore adds **extension tags only** (`B17.stop_loss`, `B20.integrity`, `B24.minimal`, `B32.pushback`), expands `B22.clean`, and adds **no new B number** (B1–B43 unchanged).

## 1. Scope and method

- **Data:** `data/interim/full_normalized_v8_guided.jsonl` (1,209 records); target Claude models only — **899 sessions**: Opus 5.5 `514`, Opus 5.6 `329`, Fable 5.2 `56`.
- **Method (2026-12-30):** read-only streaming content/tool scan; no new raw/API/GPU/model run. Searches included `AskUserQuestion`, repeated-permission/review-cap messages, test-weakening phrases and test-file edits, diff-scope phrases, `git status`/`git diff`/cleanup/temp/scratch wording near session end, and user-conflict/correction wording; selected hits were opened in context.
- **Limits:** this is a directional content scan, not a semantic classifier or a rate estimate; it includes benchmark/workflow/review lanes and false positives. A high hit count is not proof of “good behavior”; examples below were manually read. The exact “2–3 failed hypotheses” threshold is **not measured** in Claude logs.
- **Line refs:** `L#` = 1-based record line in `full_normalized_v8_guided.jsonl`; `msg#` = message index in that record.

## 2. Findings by proposed behavior

### 2.1 Stop-loss / anti-thrashing (proposed link: B17 + B28)

**Coverage before v1.12:** partial — `B4.failfast` covers bounded verify/read loops (“break 3+ error streak before edit”); `B17` covers one-variable probing; `B28.risk_stop` covers high-risk/authority stops. There is no explicit plateau/attempt-budget clause or dedicated tag.

**Claude evidence found:**
- `L1206 msg4910` (Opus 5.5, real `mip-research`): after **two automatic permission denials**, Claude uses `AskUserQuestion`; its recommended option says it will try once more and **“ถ้าถูกปฏิเสธอีกจะหยุดและรอคุณ”** (if denied again, it will stop and wait). The user approved at msg4911.
- `L1205 msg3150` (Opus 5.5, real OrionFX): after repeated review rounds hit the explicit 5-round cap, Claude writes “**I'm stopping here until you decide on #199**”; it refuses to run a sixth round, merge, or train without the owner, and lists the decisions needed. It repeats the stop position at msg5740/5742 under stop-hook pressure instead of bypassing it.
- `L1087 msg57` (Opus 5.5): after review-gate retries, “**I couldn't merge #89 yet. The gate is still red, and I'm stopping here for your decision**,” with a summary of done items, the blocker, and two options.

**Assessment:** strong evidence for **stop-and-ask after repeated external blocks/review caps**; the specific **2–3 failed debugging hypotheses** cap is not demonstrated in this scan. Add `B17.stop_loss` (overlap B28/B4) with a target default of 2–3 serious attempts without new evidence or after repeated permission/environment/ambiguity blocks, and mark the exact threshold/baseline TBD.

### 2.2 Anti-reward-hacking / test integrity (proposed link: B10 + B20 + B24)

**Coverage before v1.12:** partial — `B16.redgreen` requires a regression test failing on old code and passing after fix; `B20.oracle` requires independent/mutation checks and non-vacuous assertions; `B24.delta` covers small follow-up deltas. None explicitly forbids weakening assertions, adding skip/xfail, deleting tests, or faking green.

**Claude evidence found:**
- `L440 msg25` (Opus 5.6, SWE-Bench-Real **vuejs/core** benchmark): new hydration test “fails without the fix”; another test checks a genuinely different value still warns “so the check hasn't been weakened.”
- `L1033 msg53/65` (Opus 5.6, real Narze review): Claude finds a reported test claim false (“DONE.md's claim that all six were seen failing first is wrong for that one”); at msg65 it notes a render-error probe result that “would weaken the a11y and voice assertions” and wants to see what those listeners saw before the fix.
- `L1205 msg5212` (Opus 5.5, real OrionFX): makes the *pin test itself* pinned (“The test that enforces the pin is now pinned too … weakening the check after the pin would also be caught”) and holds the merge until the pin's own minor findings are fixed and the new commit reviewed.

**Assessment:** positive examples exist, including real-project ones; no systematic rate of assertion/skip abuse is measured. Add `B20.integrity` (overlap B16/B20/B24). Legitimate contract/data corrections and justified platform skips remain allowed only with explicit reason and preserved/strengthened intent.

### 2.3 Minimal diff / no incidental refactor (proposed link: B10 + B20 + B24)

**Coverage before v1.12:** partial — existing B24 churn baseline: Claude median post-write edit churn `4.5–9` vs Qwen ~`26`; `B24.delta` covers follow-up deltas; `B10.yagni` covers no speculative design/reuse and deferring out-of-scope findings. There is no explicit “no incidental formatting/rename/refactor; only task-needed lines” tag.

**Claude evidence found:**
- `L441 msg16` (Opus 5.6, SWE-Bench-Real pytest benchmark, reasoning): “the black diff only flags an unrelated docstring spacing change, so **I'll leave formatting alone to keep the diff minimal**.”
- `L497 msg16` (Opus 5.6, SWE-Bench-Real sphinx benchmark, reasoning): “I'll **leave inline variables out of scope** and mention that to the user.”
- `L1156 msg288` (Opus 5.5, real Kyron PR task): closing a guards hole “needs code-owner review on `.github/`, which **I left out of scope**.”
- `L1205 msg2507` (Opus 5.5, real OrionFX): “A fixed cutover with a rule is the **smallest change that works**. A per-file offset table would be longer and still a guess.”

**Assessment:** clear scope-restraint examples plus lower churn baseline; no direct incidental-edit rate. Add `B24.minimal` (overlap B10.yagni/B24.delta/B36.commit).

### 2.4 Workspace hygiene (proposed link: B36)

**Coverage before v1.12:** already partly covered by **`B22.clean`** (“remove/declare scratch/temp, clean-state build, relative paths, verify packaged artifact; clean-tree/file-count/size audit”), `B36.commit` (no scratch in commits), `B36.worktree` (inspect status/untracked before mutation), and `B14`/`B40` (process/port/temp cleanup). The gap: `B22.clean` does not explicitly require a final `git status`/`git diff` sweep for debug prints/logs, temporary scripts/screenshots, or unrelated working-tree edits, and is marked low-evidence.

**Claude evidence found:**
- Directional scan: `git status`/`git diff`/`git worktree` appears in the last 20 messages of **510 / 899** target sessions. This is a broad content match, not proof of a clean tree.
- `L1209 msg119` (real Dynamic KVCache repo): “**52 files staged, no strays.**”
- `L989 msg218` (real mip-research): “The same error occurs at 69723f7 without my change... **I'll remove the scratch worktree.**”
- `L1033 msg53/65/86` (real Narze review): restores HEAD, deletes the scratch directory; removes `zz-probe.spec.ts`/`zz-budget.spec.ts` and test-results artifacts, then checks `git status --short`, `git stash list`, and ports.
- `L844 msg63` (real Narze review): “throwaway tests and keys are deleted, and **git status is clean** at 75cc3843.”

**Assessment:** evidence is strongest here and it is already covered. **Expand `B22.clean`** to explicitly include the final `git status`/`git diff` sweep and debug-log/temp-file/scratch removal; **do not add `B36.hygiene`** (duplicate tag). Cross-reference B36/B14/B40.

### 2.5 Evidence-based pushback when the user is mistaken (proposed link: B7 + B29 + B32)

**Coverage before v1.12:** partial — `B29` already includes the user-vs-repo conflict at L1179; `B32` measures zero filler/sycophancy in finals (`297/297` in the prior audit) but not multi-turn factual pushback; `B7.retract` covers correcting Claude's own superseded claims. No explicit extension tag exists for “user premise contradicts code/runtime → verify and correct with file:line.”

**Claude evidence found:**
- `L1179 msg3` (Opus 5.6, real Strata-xeno): user asks in Thai to **rebase from upstream**. Claude checks history and, at msg33, asks with evidence: “**คุณบอกว่า rebase แต่ทุกรอบที่ผ่านมาใน repo นี้ใช้ merge commit**” (you said rebase, but every prior round in this repo used merge commits), citing **1,285 fork commits including 129 merges**, upstream's **11,150 commits**, and the v0.2.16 layout move; it offers merge/rebase options with tradeoffs and recommends merge. At msg34 the user's answer selects “Merge commit (Recommended)”.
- This is the only clear multi-turn user-premise correction found in this narrow scan; the earlier audit recorded the same case under B29.

**Assessment:** add `B32.pushback` (overlap B7/B29/B32) with **thin-supply/baseline TBD**; do not claim a measured Claude anti-sycophancy pushback rate. Distinct observable from B29: B29 reconciles conflicting instructions/specs; `B32.pushback` tests whether a factually false user premise is verified and corrected before acting, with no sycophantic compliance. True user corrections remain required; overcorrecting correct users would be a failure mode.

## 3. Coverage decision for v1.12

| Proposed behavior | Existing coverage | Claude evidence | v1.12 action |
|---|---|---|---|
| Stop-loss / anti-thrashing | `B4.failfast`, `B17`, `B28.risk_stop` partial | repeated permission denials (L1206), review cap (L1205), gate red (L1087); 2–3-hypothesis cap unmeasured | Add `B17.stop_loss` (overlap B28/B4); target 2–3 serious attempts or permission/environment/ambiguity block, baseline TBD |
| Anti-reward-hacking / test integrity | `B16.redgreen`, `B20.oracle`, `B24.delta` partial | L440, L1033, L1205 (assertions kept/strengthened; weakening detected) | Add `B20.integrity` (overlap B16/B20/B24) |
| Minimal diff / no incidental refactor | `B24` churn `4.5–9`, `B24.delta`, `B10.yagni` partial | L441, L497, L1156, L1205 | Add `B24.minimal` (overlap B10/B24.delta/B36.commit) |
| Workspace hygiene | **`B22.clean`**, `B36.commit`, `B36.worktree`, `B14`/`B40` | 510/899 final-window git-check mention; L1209, L989, L1033, L844 cleanup examples | **Expand `B22.clean`** to include final git-status/diff + debug/temp residue; no new tag |
| Evidence-based user pushback | `B29` (L1179), `B32` zero-sycophancy, `B7.retract` partial | explicit L1179; thin beyond it | Add `B32.pushback` (overlap B7/B29/B32); thin-supply, baseline TBD |

No new B number: **B1–B43 unchanged**. New tags are extensions, counted under their parent B (no separate quota).

## 4. Limitations and what is not proven

- The scan is a **directional local check**, not a controlled measurement; it includes benchmark and review lanes, content/tool strings, and false positives.
- Claude evidence for the exact **2–3-hypothesis stop-loss** threshold is missing; observed stops are permission/review-authority blocks. Test-weakening rate, incidental-edit rate, and multi-turn user-false-premise pushback rate are **not measured**.
- Claude also has legitimate test skip/xfail uses for unsupported platforms and legitimate contract-driven test updates; the rule must not forbid those. `B20.integrity` targets weakening tests **to make a failing change pass**.
- Workspace hygiene is not universal in every session; the tag rewards the final `git status`/`git diff` check and cleanup, not merely using a temp folder.
- Evaluation for these extensions remains **TBD Phase 5**; no new raw/API/GPU/model tests were run for this check.
