# DONE — Agent Session Log

> Newest entry on top. One dated `##` heading per shipped unit so an agent can jump to one.
> When this crosses ~a few hundred lines or a phase closes, move older entries to
> `DONE-archive-period.md` and leave a redirect line here.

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
