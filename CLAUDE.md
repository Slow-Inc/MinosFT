# MinosFT — Agent Operating Manual

> **North-star:** this repo is **agent-primary** — the coding agent is the main
> developer. These files are its durable working memory, not team paperwork.
> A fresh agent recovers state here instead of asking.

`Slow-Inc/MinosFT` is a **public** Python LoRA SFT / Distillation pipeline for
training **`Qwen4-35B-A3B`** toward **Tool-first** behavior from Claude Code
and Antigravity session logs (Fable 5.2, Opus 5.6, Opus 5.5, Gemini 4) — teaching real `call -> observe -> fix -> verify`
trajectories instead of stripping `<think>` blocks or hallucinating runtime
output. The operating layer below is installed at the **Active** tier.

---

## standing default — `using-t4`

**`using-t4` is a standing default, not a one-time pointer.** Re-route through
its map **at every phase boundary**, and name the boundary when you cross it:

- after writing code → `/simplify` (before committing)
- before merge / ship → `/code-review` + `/scrutinize`
- touched auth / secrets / any trust boundary → `/security-review`
- a bug / stack trace / failing test → `/debug-mantra`
- after a fix lands → `/post-mortem` (records layer)

**A check at task start does not discharge a later trigger.** Reading the map
once at session start never retires the boundaries above — re-enter it each time
one is crossed.

---

## session-start read protocol

At the start of every session, in order, and **stop pulling detail once you
have enough for the task** (retrieval-first — never whole-file scan):

1. **`Obsidian-MinosFT/Home.md`** — the team memory vault Map-of-Content. Skim
   the one-line descriptions; open only the notes the task touches.
2. **`docs/OPEN-WORK-LEDGER.md`** — what is still open (GitHub-tracked *and*
   MD-only). The 🔴 UNTRACKED rows are the highest miss-risk.
3. The relevant GitHub issue(s) — `gh issue view <n> --comments`.
4. `DONE.md` / survey-manifest / Serena `mem:core` — **only** if the task needs
   history, prior-scan provenance, or code-structure context. Not by default.

---

## repo layout

```
/
├── CLAUDE.md                  ← this file (operating manual)
├── README.md                  ← project overview, dataset inventory, roadmap
├── CONTEXT.md                 ← system context (current state, the 2026-12-22 pipeline design, safety)
├── UBIQUITOUS_LANGUAGE.md     ← canonical glossary (bilingual EN/TH)
├── PRODUCT.md                 ← product brief (target harnesses, principles, metrics)
├── DESIGN.md                  ← CLI / artifact / YAML output conventions (no web UI)
├── DONE.md                    ← ship log (append-only, newest on top)
├── .gitignore                 ← blocks data/, *.jsonl, checkpoints, .venv, .env
├── Obsidian-MinosFT/          ← team memory vault (Home.md = MoC index)
├── docs/
│   ├── OPEN-WORK-LEDGER.md    ← consolidated open-work index
│   ├── audit_report.md        ← output of 01_audit_logs (2026-12-22)
│   ├── remote-collection-guide.md ← prompt for collecting logs on another machine
│   ├── agents/                ← workflow / issue-tracker / triage-labels / domain / colab
│   ├── adr/                   ← architecture decision records
│   ├── reports/               ← post-mortems, impact register, bug catalog, survey-manifest
│   ├── research/              ← references.md (every cited paper)
│   └── superpowers/           ← plans/ + specs/
├── configs/                   ← filter_rules.yaml
├── data/                      ← (GITIGNORED) interim/ processed*/ — never commit
├── scripts/                   ← 01_audit_logs → 02_redact_normalize → 05_translate_claude_thinking apply → 03_filter_rebalance;
│                                04_make_reasoning_anchors (unused), ge_batch_runner.py, bench_runner/
├── train/                     ← run_lora.py, chat_mask.py, check_dataset.py, probe_lora.py, setup_vm.sh, merge_lora_gguf.py (Colab A100)
├── eval/                      ← harness_eval.py, judge.py (8 criteria), tasks.py, reasoning.py
├── tests/                     ← pytest suite for scripts/, train/, eval/
├── .claude/                   ← hooks layer (session-start, per-turn, PreToolUse gate)
├── .githooks/                 ← guards layer (pre-push; agent-agnostic)
└── .github/workflows/         ← CI gate (t4-verify: pytest)
```

---

## commands

- **Fast verify:** `python -m pytest tests/ -q` (about 2 s). No lint or typecheck is configured yet.
- **Ship gate:** `.claude/t4.json` `"verify"` and `.github/workflows/t4-verify.yml` both run the command above; keep them in sync (unit only; leave long training/eval runs out of the merge gate). The hooks read `.claude/t4.json` from the checkout the session was started in, so start sessions from a checkout of `main`.
- Runtime: **Python 3.11** for the data/training/eval pipeline. The suite needs only `pytest pyyaml zstandard numpy`; there is no frontend and no e2e suite.
- Tracker: **GitHub Issues** on `Slow-Inc/MinosFT` via `gh` (see `docs/agents/issue-tracker.md`).

---

## Agent skills

Configuration files consumed by agent skills in this repo:

- **Issue tracker:** `docs/agents/issue-tracker.md` — GitHub Issues on `Slow-Inc/MinosFT` via `gh` (full path on this machine: `"C:\Program Files\GitHub CLI\gh.exe"`), bilingual EN + TH full-mirror rule for issue/PRD/PR bodies, PRs as a request surface: no.
- **Triage labels:** `docs/agents/triage-labels.md` — 5 canonical pocock roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) plus T4 groups (Type, Severity, Lifecycle, Component: `data-pipeline`, `training`, `eval`, `infra`). `security` must be `critical` or `Major`.
- **Colab:** `docs/agents/colab.md` — read it before any Colab call. Rules carried over from `dynamic-kvcache` and `mip-research`; originals in `docs/agents/colab-source-rules.md`.
- **Domain docs:** `docs/agents/domain.md` — single-context layout pointing to `CONTEXT.md`, `UBIQUITOUS_LANGUAGE.md`, and `docs/adr/`, with proceed-silently and ADR-conflict rules.
- **Workflow:** `docs/agents/workflow.md` — `grill-me` → `grill-with-docs` → survey change sites → `to-prd` → `to-issues` → `tdd`, plus auto-triggered skills.

**Companion ecosystems (verified 2026-12-22):**
- **matt pocock** — installed and active (`C:\Users\xenod\.agents\skills\`: `setup-matt-pocock-skills`, `grilling`, `to-prd`, `to-issues`, `triage`, etc.).
- **superpowers** — installed and active (`C:\Users\xenod\.agents\skills\` / plugin: `using-superpowers`, `test-driven-development`, `systematic-debugging`, `writing-plans`, `verification-before-completion`, etc.).
- **9arm** — installed and active (`C:\Users\xenod\.agents\skills\`: `debug-mantra`, `scrutinize`, `post-mortem`, `qwen-agent`, etc.).

---

## dev-notification protocol

The agent runs long / unattended. Surface a reaching-a-decision or done moment
to the developer's phone — prefer the repo's real toast script
(`scripts/notify.ps1`, once it exists) over a built-in push tool. Notify on: a
TDD cycle completing, a long task finishing and needing a confirm (before
closing issues / merging), or an AFK batch done. **Not** routine sub-progress.

---

## writing conventions (bilingual)

- **Chat / reports / status → single language: Thai** (the developer's). Code,
  commit messages, inline comments, identifiers stay **English**.
- **GitHub tracker bodies (issue / PRD / PR) → bilingual**: English + a full
  Thai mirror of exactly the same depth (never a summary). See
  `docs/agents/issue-tracker.md` and `t4-dev-workflow`.
- **Governance docs** (`CONTEXT.md`, `UBIQUITOUS_LANGUAGE.md`, `PRODUCT.md`,
  `DESIGN.md`, `docs/agents/*`) use `<!-- lang:en --> … <!-- lang:end -->` /
  `<!-- lang:th -->` markers with a full Thai mirror.
- **Glossary is load-bearing:** any domain concept in an issue title, hypothesis,
  test name, or PR uses the exact bold term from `UBIQUITOUS_LANGUAGE.md`.

---

## data safety (critical — from README §7)

- **Never commit `data/` or raw `*.jsonl` session logs to Git.** They may
  contain API keys, credentials, private source code, and personal machine paths
  (e.g. `C:\Users\xenod\...`). `.gitignore` excludes them; never force-add.
- Before sharing any dataset slice or sample outside this machine, run the
  redact stage and manually inspect the diff/output at least once.

---

## delegation (`clink`) — **not wired**

`clink` (PAL delegation to other AI CLIs) is **declined by the developer** for
this repo. Do not wire `clink-subagents` / `clink-masteragent` here. If
delegation is ever wanted, ask the developer first and record the decision in
this file. Everything else in this repo runs inline.

---

## hard gates (mechanically enforced)

- **PRD → issues → PR.** Never open a PR without a referenced issue. Issues are
  the source of truth.
- **TDD is mandatory** for features and bugfixes (red → green → refactor).
- **Pre-push guards** (`.githooks/`, enabled per clone via
  `git config core.hooksPath .githooks`): issue reference, tree budget, gate
  ledger. Enable once per clone — it is local config, not shipped.
- **Close issues with a stated reason** — never silently.

---

## session end

Before the session ends, report each rule that **did not hold** as a
`skill-feedback` issue on `xenodeve/xeno-skills` (`--repo xenodeve/xeno-skills`
on every call). Search `--state all` first and comment on the existing issue
rather than opening a second. One issue per rule. Record what was actually
written or done, quoted — including the awkward cases. If the tracker is
unreachable, say so in the session report instead of skipping quietly.
