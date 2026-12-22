# Open Work Ledger — consolidated single source (2026-12-22)

> **Why this file exists:** open work was scattered across GitHub issues, ADRs, plans, and
> DONE.md. Agents read issues but often miss the MD. This ledger consolidates **everything
> still open** — GitHub-tracked **and** MD-only — into one place, deduped, with a phased plan.
> **Read this file at session start (it is linked from CLAUDE.md).** When you finish an item,
> update its row here AND its GitHub issue; when you discover new work, add a row here and
> (for anything non-trivial) file an issue so it doesn't vanish into MD again.

**Legend:** ✅ done, pending merge · 🟢 buildable now · 🟡 gated (needs merge / resource /
decision) · 🔴 **UNTRACKED** (MD-only, no GitHub issue — highest miss-risk)

---

## Track 1 — MinosFT Pipeline & Training Roadmap (`README.md` §7)

| Item | Status | Gate | Next action |
|---|---|---|---|
| Run `scripts/01_audit_logs.py` (read-only audit of text, `thinking`, `signature`, base64, `is_error`, `compact` markers, `tool_result` > 20k chars, MCP tools) (#2) | ✅ | Merged via PR #3 (`88ed73f`) | Done (`README.md:141`) |
| Define sanitize, truncation, MCP mapping, and domain rebalance weights in `configs/filter_rules.yaml` (#2) | ✅ | Merged via PR #3 (`88ed73f`) | Done (`README.md:142`) |
| Build `scripts/02_redact_normalize.py` (`Qwen4-35B-A3B` chat template + secret/path redaction + Thai Prose Source Policy + CJK filter) and visually inspect real samples (#4) | ✅ | Pending review & merge (`feat/4-redact-normalize`) | Verify `tests/test_redact_normalize.py` + bounded dry-run manifest and merge #4 (`README.md:143`) |
| Fix Claude `message.id` dedup dropping thinking and parallel tool calls (#6) | ✅ | Merged via PR #7 (`f577da2`) | Done |
| Allow pre-4 Gemini as language-only data and raise Argon to the Neon tier (#8, ADR 0002) | ✅ | Pending review & merge (`feat/gemini-pre4-language-only`) | Review and merge; `03_filter_rebalance.py` must honour `training_use` |
| Redactor covers common credential formats and personal emails; `--sanitize` cleans imported exports (#10) | ✅ | Pending review & merge (`fix/redactor-credential-formats`, stacked on PR #9) | Merge PR #9 first |
| Recover 14 Gemini 4 sessions that start with `SYSTEM_MESSAGE` and have no user message, so the normalizer drops them | 🔴 | — | File issue (`data-pipeline`, `Feature`) |
| Source Trivial-prompt Calibration and Pure Reasoning Anchor data (0 tool-free sessions in the `claude` and `antigravity` output), plus more Gemini 4 sessions (21 after #8) | 🔴 | Developer decision on sources | File issue (`data-pipeline`, `Feature`) |
| `scripts/01_audit_logs.py` counts Claude log records as turns: 96,015 reported vs 52,561 unique `message.id` | 🔴 | — | File issue (`data-pipeline`, `bug`); correct README §3 and `docs/audit_report.md` |
| Build `scripts/03_filter_rebalance.py` (segment main sessions, truncate long `tool_result`, upweight Recovery trajectories, session-level train/val split) | 🔴 | `02_redact_normalize.py` | File issue (`data-pipeline`, `Feature`) (`README.md:124`) |
| Benchmark LoRA/QLoRA memory & throughput on local dual-GPU hardware (28GB VRAM / 48GB DDR5) | 🔴 | Target training framework & `Qwen4-35B-A3B` config | File issue (`training`, `Optimization`); lock batch size, sequence length, offloading config (`README.md:144`) |
| Train first LoRA baseline (`train/run_lora.py`, `configs/lora_qwen4_35b_a3b.yaml`) and evaluate vs base model on Deepseek Harness / OpenCode Browser / `Strata-xeno` | 🔴 | Processed dataset + hardware benchmark | File issue (`training` + `eval`, `Feature`) (`README.md:145`) |

---

## Track 2 — Bootstrap Follow-ups & CI Hardening (`infra`)

| Item | Status | Gate | Next action |
|---|---|---|---|
| Commit & push Active-tier T4 bootstrap files to `main` | 🟢 | Developer inspection | Review working tree diff and commit when approved |
| Swap `.github/workflows/t4-verify.yml` (and decide on `t4-e2e.yml`) from Bun/Playwright template to Python checks (`pytest`, `ruff`, typecheck) | 🟡 | Python tooling choice (`uv`/`pip`/`poetry`, `ruff`, `mypy`/`pyright`) | Update workflows once first Python scaffold lands |
| Arm `.claude/t4.json` `"verify"` and record commands in `CLAUDE.md` | 🟡 | First Python code + tests landing | Set `"verify"` to the fast check command (unit + lint) and keep in sync with `t4-verify.yml` |
| Create `T4 main gate` ruleset on `main` | 🟡 | First CI run reporting required checks | Configure required status checks (`lint`, `typecheck`, `test`, `build` or Python equivalents), disallow direct pushes to `main` |
| Enable GitHub `security_and_analysis` (Dependabot alerts / secret scanning / CodeQL) | 🟡 | Developer decision (optional) | Enable in repository settings if desired for this public repo (especially helpful given session-log secret-redaction risks) |

---

## Management Plan — phased execution order

**Phase 0 — Land the bootstrap.** Inspect the working tree, commit the Active-tier T4 operating layer, and confirm `.githooks/` is enabled per clone (`git config core.hooksPath .githooks`).
**Phase 1 — Tracking hygiene.** File GitHub issues (bilingual EN+TH) for the 🔴 UNTRACKED Roadmap items in Track 1 so they are tracked before implementation starts.
**Phase 2 — Data pipeline & first Python gate.** Implement `scripts/01_audit_logs.py` with tests, choose Python tooling, update `t4-verify.yml` for Python, and arm `.claude/t4.json` `"verify"`.
**Phase 3 — Rules, normalization & hardware benchmark.** Produce `docs/audit_report.md`, lock `configs/filter_rules.yaml`, build `02_redact_normalize.py` and `03_filter_rebalance.py`, and benchmark LoRA/QLoRA on 28GB VRAM / 48GB DDR5.
**Phase 4 — Baseline training, eval & server-side gate.** Train LoRA baseline, evaluate against the base model on all target harnesses, and activate the `T4 main gate` ruleset on `main`.

**Gating summary:** `scripts/01_audit_logs.py` (Phase 2) is the multiplier — its real numbers unblock `configs/filter_rules.yaml`, secret/path redaction, normalization, and domain rebalancing, while also landing the first Python code that arms local and server-side CI gates.
