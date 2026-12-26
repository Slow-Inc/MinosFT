# Open Work Ledger — consolidated single source (2026-12-25)

> **Why this file exists:** open work was scattered across GitHub issues, ADRs, plans, and
> DONE.md. Agents read issues but often miss the MD. This ledger consolidates **everything
> still open** — GitHub-tracked **and** MD-only — into one place, deduped, with a phased plan.
> **Read this file at session start (it is linked from CLAUDE.md).** When you finish an item,
> update its row here AND its GitHub issue; when you discover new work, add a row here and
> (for anything non-trivial) file an issue so it doesn't vanish into MD again.

**Legend:** ✅ done, pending merge · 🟢 buildable now · 🟡 gated (needs merge / resource /
decision) · 🔴 **UNTRACKED** (MD-only, no GitHub issue — highest miss-risk)

---

## Track 1 — MinosFT Data Pipeline, Training & Eval

| Item | Status | Gate | Next action |
|---|---|---|---|
| Audit logs & `configs/filter_rules.yaml` (#2) | ✅ | Merged via PR #3 (`88ed73f`) | Done |
| Build `scripts/02_redact_normalize.py` (#4) | ✅ | Merged via PR #5 (`54876e0`) | Done |
| Fix Claude `message.id` dedup dropping thinking & parallel calls (#6) | ✅ | Merged via PR #7 (`f577da2`) | Done |
| Allow pre-4 Gemini as language-only data and raise Argon to Neon tier (#8, ADR 0002) | ✅ | Merged via PR #9 (`eea6e2f`) | Done |
| Redactor covers common credential formats, personal emails & `--sanitize` (#10) | ✅ | Merged via PR #11 (`91b49ed`) | Done |
| Bring Colab rules of `dynamic-kvcache` and `mip-research` into MinosFT (#14) | ✅ | Merged via PR #15 (`e1e6251`) | Done |
| Q4 GGUF Colab A100 training probe & stochastic Q8_0 merge (`train/merge_lora_gguf.py`) (#12) | ✅ | Merged via PR #17 (`9942791`); #12 closed 2026-12-24 (code shipped; its three measurement criteria moved to the Round 2g row) | Done |
| Build `scripts/03_filter_rebalance.py`, Round 2 dataset & 8-criteria eval diagnostics (#13, #16) | ✅ | Merged via PR #18 (`5cfed58`); #13 closed 2026-12-24; #16 open | #16 stays open until the Round 2g eval |
| Let `03_filter_rebalance.py` take `--examples` prebuilt replacements (#19) | ✅ | Merged via PR #20 (`7d4a35f`) | Done |
| CJK leakage gate and eval detect Hangul and Kana (#21) | ✅ | Merged via PR #22 (`2b78432`) | Done |
| Record build input files in `manifest.json` (#23) | ✅ | Merged via PR #24 (`6722b24`) | Done |
| Keep clink-delegated runs as subagent data (#25) | ✅ | Merged via PR #26 (`e34ce00`) | Done |
| Favor multi-step edit→verify loops, protect planning rows, recalibrate slice targets, translate 2,211 Claude Thai `<think>` turns (`05_translate_claude_thinking.py`) & add reusable `ge_batch_runner.py` (#27) | ✅ | Merged via PR #28 (`06902b5`, into `feat/25-keep-clink-runs`, reached `main` with PR #26); #27 closed 2026-12-24 | Done |
| English-prose collection (`collector_en_language`) fixes every answer at 650–1150 chars and, in 4 of the first 12 batches, one `Key trade-offs:` / `Next steps:` layout (#31) | 🟡 | Developer: fix after the collection finishes, **before** the Round 2g run | Pick an option on #31, measure the length/layout spread of the English `language` rows, close #31 |
| Train Round 2g LoRA on `data/processed_r2g_v2` (built 2026-12-26: 1,939 examples, 18.6M tokens, #78–#81; `DONE.md`) and evaluate vs Base `Qwen4-35B-A3B` across all 8 criteria on Deepseek Harness / OpenCode Browser / `Strata-xeno` | 🟡 | The memory and speed probe in the row below; #31 still open (the v2 English prose is in the set) | Probe, then launch the Colab A100 run with `--max-tokens 32768` & evaluate the merged GGUF. Also record the three criteria carried over from closed #12: peak VRAM + seconds/step + versions per length that fits; the merged GGUF loads in Strata and gives the taught answer while the base does not; the VM is stopped after the run |
| `data/processed_r2g_v2` is built from the branch `feat/80-dense-selection`, which is not on `main`: #78, #79, #80, #81 have no pull request yet, and `fix/filter-false-drops` (PR #76) is unmerged below them | 🟡 | The developer's word to push | `/scrutinize` #80 and `/code-review` #81, push, open the pull requests (retarget the children to `main` before a parent merges). The older `data/processed_r2g` (2026-12-24) is superseded and kept for reference |
| Selection fixes of 2026-12-25: template tags (#32), loops first (#33), failing test runs (#36), `high_pass_share` (#41, unset again by #47), session cap `0.06` (#49), Fable as teacher (#53) | ✅ | Merged via PRs #34, #35, #44, #45, #48, #50, #54 | Done — see `DONE.md` |
| Eval: `build` tasks and thinking before the first action (#51) | ✅ | Merged via PR #52 (`d70df6c`) | Done |
| Measure base `Qwen4-35B-A3B` on the `build` tasks and re-run it on the fixed engine with the diagnostics (#16) | 🟡 | A server with the base model | Run `eval/harness_eval.py`; a base result saved before #51 is refused by `eval/judge.py` |
| A weak resumed window discards the rest of its task (#37) | 🟢 | — | TDD in `build_examples` |
| `FAILURE_RE` misses harness denials, Internal Error and `apply_patch` verification failures (#38) | 🟢 | — | TDD |
| Split the 5,039 Codex turns dropped as harness-only (#39) | 🟢 | — | Measure, then TDD |
| Cap examples that share one opening prompt (#40) — the largest group grew from 27 to 51 with the wider session cap | 🟢 | — | TDD |
| Spend the slice target on taught tokens, not on context (#46) | 🟡 | Do after #37 (same function) | Measure the split first |
| The whole `reasoning` slice is 120 answers written by Qwen4 itself (`qwen4-self`): 99 open with a `##` heading, 115 use bold, 44.9 words per sentence against 24.4 for Gemini v2 — the style the fine-tune is meant to remove | 🔴 | Developer: agree to a rewrite | Have Gemini rewrite the answers; every one ends in `Answer: <value>`, so correctness can be checked |
| Revised 3-tier teacher & language hierarchy + drop GPT + Qwen4-35B-A3B benchmark rationale & Opus 5.6 Frontend/3D/High-Agency targets (2026-12-25): **Claude + Gemini 4 only** (`codex`/`opencode` disabled; merged via PR #58 `b75560e`, closing #57 and #40). **Base model (`Qwen4-35B-A3B`)** already has strong capability (~56.8B gross / 3B active, DeepSWE `61.8`, GPQA `~86.9%`, WebDev Arena `~1565 Elo`) — bottleneck is behavioral policy (loops, tool hesitation, generic UI prior, disconnected 3D primitive stacks, spec-dependency on short prompts). **Plan:** SFT-first (Round 2g), conditional Stage 2 DPO/ORPO only if loops remain after eval; collect `Opus 5.6` `xHigh` (`o06`–`o35` Frontend/3D, `a01`–`a14` Awwwards/Libraries, **`u01`–`u20` One-Liner CoT Self-Briefing**) + `144` Opus 5.6 pure-reasoning anchors + `30` TH+EN non-coding creativity prompts (`c01`–`c30`). **Keep-All Protected Rule:** keep 100% of useful `Fable 5.2` + `Opus 5.6` sessions/turns, and since 2026-12-26 `Opus 5.5` (#73) (only strip empty/aborted sessions, `base64` blobs, secrets, CJK; check `xHigh` vs `max_tokens: 16,384` on rebuild) ([note](../Obsidian-MinosFT/project/fable-52-priority-and-language.md)) | 🟡 | Finish `u01`–`u20` (priority, `xHigh`) + `o06`–`o35` + `a01`–`a14` + `OPUS56_PROMPT.md` (`0/144`) + `c01`–`c30` before Round 2g rebuild | Pipeline changes landed on `main` (`b75560e`, `362 passed`); collect remaining packs, enforce protected keep-all for `Fable 5.2` + `Opus 5.6`, then rebuild `processed_r2g` |
| Claude Code keeps thinking summaries since 2026-12-25 (`showThinkingSummaries`); what share of the new blocks survive `02`/`03`, and whether a summary still reads as a short thought before an action, is unmeasured | 🔴 | A day of logs | Run `02_redact_normalize.py` on the new logs, count taught turns with thinking, read samples |
| Good teacher turns lost by the filters (#72, #73, #74) and no count of why (#75) | ✅ | PR for #72–#75 | Read `turn_outcomes` in the manifest at the next rebuild |
| Opus 5.5 stays, at `max_off_share: 0.20` (developer, 2026-12-26: keep it unless Opus 5.6 / Fable 5.2 can replace it; they cannot yet). Trial on the r2g pool + the new logs + SWE-Bench-Real: without Opus 5.5 the taught turns with thinking fall 4,655 -> 3,520. The share does not bind there (5.3% used; 0.30 selects the same set) | 🟡 | Collect long, multi-request sessions (git, continued work) with Opus 5.6 / Fable 5.2 and thinking on, then measure again | An earlier note here blamed the share; it came from a quarter of the old logs, which held few Opus 5.5 turns with thinking |
| `02` still drops a turn that its loop detector flags together with its calls and results (12 turns in the 191 new logs), which #74 ended for CJK only | 🔴 | — | Keep it as `context_only`, as for CJK |
| Thinking made of status lines ("Still writing the code..." three or more times) is taught: 44 of the 2,181 taught turns of the 191 new logs, 37 before #72 | 🔴 | — | Strip the lines, or count them as a loop |
| The host-name mask of `03` misses a name right after an escaped line break (`\nDESKTOP-…`), because it runs on JSON text; no case in the local data | 🔴 | — | Allow `\n`, `\r`, `\t` before the name, as the e-mail pattern does |
| Neither training speed (`seconds_per_token`) nor peak memory at 32,768 tokens has been read on an A100. `train/run_lora.py` defaults to `--max-tokens 16384`, and 89% of the tokens of `processed_r2g_v2` are in examples longer than that. The only reading is 29.3 GB at 16K, so 32K is estimated at 38–39 GB: an estimate, not a measurement | 🔴 | An A100 80 GB (or G4) session | Run `--max-steps` with `--max-tokens 32768` first; read `first_step_peak_gb` and `seconds_per_token`, then `--fit`. If 2 epochs of 15.6M tokens do not fit `--train-min 110`, raise `min_taught_chars_per_token` |
| #77: a remote log of a disabled source (`gpt-*`) can still enter through `03`'s inputs; the 2026-12-26 build avoids it with a file of the enabled sources only | 🔴 | — | Make `03` refuse a session of a disabled source, with a test |
| #80 follow-ups: an example left out as a near copy is not replaced by the next best of its session; sessions that open with the same message share one session id and so one limit of 10; `max_session_share`, the tool-slice shares of `slice_shares` / `target_tokens` and the tool branch of `fill_off` no longer steer the build; `largest_same_prompt` counts tool-use examples that the per-prompt limit no longer covers; `max_examples_per_session: 10.0` raises `TypeError` | 🟡 | — | Decide whether the limit moves into `fits()`; remove or relabel the settings that do nothing |
| Validation holds 16.1% of the tokens of `processed_r2g_v2` at `validation_share: 0.10` (35 of 273 tool-use sessions, 6 of them at the limit of 10), and `run_lora.py` evaluates a third of it every 50 steps | 🟡 | The speed probe | If evaluation takes a large part of the 110 minutes, lower `validation_share` or evaluate less often |
| `05 … apply` truncates its input when `--out` is the same file, and writes no record of which translations it applied; a translated turn joined with a Thai announcement can still be blanked by `03` (6 turns measured); 46 Opus 5.5 turns have no translation | 🟡 | — | Refuse `--out` equal to an input; write the counts next to the output |
| Private-name replacement (#81) still misses a short name glued to a letter or digit (`name2`, `getNamePath`), after escapes other than `\b \n \r \t`, and in fullwidth letters; the built set was scanned for the user name and holds it 0 times | 🟡 | — | Scan every built set for each listed name without word boundaries, as the last check of 2026-12-26 did, and make that scan part of `check_dataset` |
| Collections that are thin in `processed_r2g_v2`: SWE-Bench-Real 3.6% of the tokens with 1 taught edit call, Creativity 1.1%, Frontend 16 taught edit calls in 109 examples | 🟡 | New collection runs | Decide after the first evaluation of Round 2g |
| `reasoning` (67k of 500k tokens), `trivial` (65k) and `language` (210k) are far under their slice targets | 🟡 | #31 and the `qwen4-self` row | Use the v2 English prose at the next rebuild |
| Retroactive `/code-review` + `/scrutinize` of `f577da2..4544746` — PRs #9–#26 merged into `main` 2026-12-24 11:53–11:56 UTC (#28 into `feat/25` at 11:52) with 0 reviews | 🔴 | — | File an issue, run both reviews, file findings as issues |
| `trivial_carbon` (76 rows) is in `processed_r2g`: all 76 have empty thinking (`reasoning_effort: off`), so the rule "Carbon thinking only for multi-step planning" holds (Carbon thinking appears only in 10 `planning` rows, `high`); whether Carbon's visible prose may teach `trivial` answers was not stated by the developer ([note](../Obsidian-MinosFT/project/gemini-carbon-planning-only.md)) | 🔴 | Developer decision | Confirm or drop before the Round 2g run |
| Recover 14 Gemini 4 sessions that start with `SYSTEM_MESSAGE` and have no user message | 🔴 | — | File issue (`data-pipeline`, `Feature`) if more Antigravity volume is needed |
| **Round 3 (Future / Optional) — Multimodal VLM LoRA for Visual Critique Taste:** Pair real screenshots from `u`/`a`/`o` folders with `Opus 5.6` `xHigh`'s post-image visual critiques + fixes (currently `blind` / `train: false` in Round 2g Text-Only SFT to prevent visual hallucination) ([note](../Obsidian-MinosFT/project/fable-52-priority-and-language.md)) | 🟡 | After Round 2g Text/Code/Workflow SFT eval passes | Build multimodal `(image, critique -> fix)` dataset from already-collected `u`/`a`/`o` artifacts without re-collecting |
| `scripts/01_audit_logs.py` counts Claude log records as turns (96,015 vs 52,561 unique `message.id`) | 🔴 | — | File issue (`data-pipeline`, `Bug`) and update `docs/audit_report.md` |

---

## Track 2 — Infrastructure & CI Hardening (`infra`)

| Item | Status | Gate | Next action |
|---|---|---|---|
| Active-tier T4 bootstrap (`#1`) | ✅ | Merged (`a2f3287`) | Done |
| Swap `.github/workflows/t4-verify.yml` from the Bun/Playwright template to `python -m pytest tests/ -q` and delete `t4-e2e.yml` (#42) | ✅ | Merged via PR #43 (`e791093`) | Done. `ruff` is not configured and stays out |
| Arm `.claude/t4.json` `"verify"` with `python -m pytest tests/ -q` (#42) | ✅ | Merged via PR #43 (`e791093`) | Keep `.claude/t4.json` in sync with `t4-verify.yml` |
| Create `T4 main gate` ruleset on `main` | 🟡 | First green Python CI run | Configure required status checks & disallow direct pushes |
| Enable GitHub `security_and_analysis` (Dependabot / secret scanning / CodeQL) | 🟡 | Developer decision (optional) | Enable in GitHub repo settings if desired |

---

## Management Plan — current execution order

1. ~~**Merge stacked data-pipeline PRs**~~ — done 2026-12-24 (#9–#28 on `main` at `4544746`, range `f577da2..4544746`), with no reviews; the retroactive review row above is the follow-up. Keep the rule: retarget child PRs to `main` before merging a parent with `--delete-branch`.
2. **Before training:** ~~rebuild~~ done 2026-12-26 as `data/processed_r2g_v2` (#78–#81). Left: the A100 probe of memory and speed at 32,768 tokens, the pull requests of #78–#81, and the developer's word on `trivial_carbon`.
   Order set by the developer's goal of 2026-12-25 (Claude's direct thinking first, Gemini-like language a close second, coding as the main use): (a) measure the base model on the `build` tasks, (b) collect and measure the new Claude and Fable thinking, (c) settle the `qwen4-self` answers and #31, (d) #40 then #37–#39 and #46, (e) rebuild.
3. **Train & evaluate Round 2g (`data/processed_r2g_v2`)** — run Colab A100 80 GB QLoRA with `--max-tokens 32768`, merge with stochastic Q8_0 (`train/merge_lora_gguf.py`), and score against base `Qwen4-35B-A3B` with `eval/harness_eval.py`.
4. **Harden the `main` gate** — CI runs `pytest` and `.claude/t4.json` `"verify"` is armed (#42); what is left is the `T4 main gate` ruleset, after the first green run on `main`.
