# Open Work Ledger — consolidated single source (2026-12-24)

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
| Allow pre-4 Gemini as language-only data and raise Argon to Neon tier (#8, ADR 0002) | ✅ | Open PR #9 (`feat/gemini-pre4-language-only`) | Review & merge (retarget child PR #11 first) |
| Redactor covers common credential formats, personal emails & `--sanitize` (#10) | ✅ | Open PR #11 (`fix/redactor-credential-formats`, stacked on #9) | Merge after PR #9 |
| Bring Colab rules of `dynamic-kvcache` and `mip-research` into MinosFT (#14) | ✅ | Open PR #15 (`docs/colab-rules`) | Review & merge |
| Q4 GGUF Colab A100 training probe & stochastic Q8_0 merge (`train/merge_lora_gguf.py`) (#12) | ✅ | Draft PR #17 (`feat/12-q4-training-probe`) | Finalize & merge after Round 2g verification |
| Build `scripts/03_filter_rebalance.py`, Round 2 dataset & 8-criteria eval diagnostics (#13, #16) | ✅ | Draft PR #18 (`feat/13-filter-rebalance`) | Retarget child PRs (#20/#22/#24/#26/#27) before merging |
| Let `03_filter_rebalance.py` take `--examples` prebuilt replacements (#19) | ✅ | Open PR #20 (`feat/19-prebuilt-examples`, stacked on #18) | Merge in stack order |
| CJK leakage gate and eval detect Hangul and Kana (#21) | ✅ | Open PR #22 (`fix/21-cjk-hangul-kana`) | Merge in stack order |
| Record build input files in `manifest.json` (#23) | ✅ | Open PR #24 (`feat/23-build-inputs`) | Merge in stack order |
| Keep clink-delegated runs as subagent data (#25) | ✅ | Open PR #26 (`feat/25-keep-clink-runs`) | Merge in stack order |
| Favor multi-step edit→verify loops, protect planning rows, recalibrate slice targets, translate 2,211 Claude Thai `<think>` turns (`05_translate_claude_thinking.py`) & add reusable `ge_batch_runner.py` (#27) | ✅ | Pending PR on `feat/27-multistep-planning-targets` (`processed_r2g` built & audited: 1,536 ex / 8.68M tok, `off_share: 0.30`, `edit_then_verify: 129`, `285` tests passing) | Open & merge PR #27 in stack order |
| Train Round 2g LoRA on `data/processed_r2g` and evaluate vs Base `Qwen4-35B-A3B` across all 8 criteria on Deepseek Harness / OpenCode Browser / `Strata-xeno` | 🟢 | `data/processed_r2g` ready (unblocked) | Launch Round 2g Colab A100 run & evaluate merged GGUF |
| Recover 14 Gemini 4 sessions that start with `SYSTEM_MESSAGE` and have no user message | 🔴 | — | File issue (`data-pipeline`, `Feature`) if more Antigravity volume is needed |
| `scripts/01_audit_logs.py` counts Claude log records as turns (96,015 vs 52,561 unique `message.id`) | 🔴 | — | File issue (`data-pipeline`, `Bug`) and update `docs/audit_report.md` |

---

## Track 2 — Infrastructure & CI Hardening (`infra`)

| Item | Status | Gate | Next action |
|---|---|---|---|
| Active-tier T4 bootstrap (`#1`) | ✅ | Merged (`a2f3287`) | Done |
| Swap `.github/workflows/t4-verify.yml` (and `t4-e2e.yml`) from Bun/Playwright template to Python checks (`pytest`, `ruff`) | 🟡 | Stacked pipeline PRs landing on `main` | Update workflows once #9–#27 merge to `main` |
| Arm `.claude/t4.json` `"verify"` with `python -m pytest -q` | 🟡 | CI workflow swap | Keep `.claude/t4.json` in sync with `t4-verify.yml` |
| Create `T4 main gate` ruleset on `main` | 🟡 | First green Python CI run | Configure required status checks & disallow direct pushes |
| Enable GitHub `security_and_analysis` (Dependabot / secret scanning / CodeQL) | 🟡 | Developer decision (optional) | Enable in GitHub repo settings if desired |

---

## Management Plan — current execution order

1. **Merge stacked data-pipeline PRs (`#9 -> #11`, `#15`, `#18 -> #20 -> #22/#24/#26 -> #27`)** — always retarget child PRs to `main` before merging a parent with `--delete-branch`.
2. **Train & evaluate Round 2g (`data/processed_r2g`)** — run Colab A100 QLoRA, merge with stochastic Q8_0 (`train/merge_lora_gguf.py`), and score against base `Qwen4-35B-A3B` with `eval/harness_eval.py`.
3. **Harden CI & `main` gate** — switch `t4-verify.yml` to `pytest`, arm `.claude/t4.json` `"verify"`, and activate the `T4 main gate` ruleset.
