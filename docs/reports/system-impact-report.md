# MinosFT — System-Impact Change & Tech-Debt Report

> Curated, report-level record of changes that **affect the running system** plus the
> **tech-debt register**. Audience: team / stakeholders / status reports. Append a dated
> section per significant batch; keep entries terse + linkable. Write "not measured" / "N/A"
> honestly — never fabricate numbers.

## 2026-12-26 — Round 2g v3: thinking from Claude only, two redaction and ignore fixes (#86, #87, #88)

- **The dataset to train on changed again.** `data/processed_r2g_v3`: 1,812 examples, 14,489,408 tokens, 3,942 taught turns (2,726 with thinking, all written by Claude). It replaces `data/processed_r2g_v2`.
- **And once more the same day (#93).** `data/processed_r2g_v3_1` is v3 without the progress lines of thinking summaries: 14,482,740 tokens, the same example and turn counts. `03` now removes such lines from the thinking of every assistant turn, taught or context. The comparison with v2 (#91) is dropped.
- **Thinking is taught from Claude only (#86, `6495c19`).** `examples.thinking_models` is `claude-*`. Gemini 4 is language data: 1,108 prose examples without tools and without thinking, 2.1% of the tokens. Its 477 tool-use examples of the pool are left out, so the real work recorded on Antigravity (22.1% of the tokens of v2) is no longer taught.
- **The translations of Opus 5.5 / Sonnet thinking stay** (developer, 2026-12-26): 365 taught turns whose wording Gemini Neon wrote from Claude's Thai thinking.
- **`02` redacts after a literal `\b` (#88, `6d38db1`)** and **`.gitignore` covers compressed exports and databases (#87, `8278a01`).** The normalized files under `data/interim/` were not rebuilt; the built set was scanned instead (user name 0, no token of a known format).
- **Training moves off Colab.** No A100 80 GB or G4 was given on 2026-12-26; the developer chose RunPod and rents nothing before the set is final. Peak memory and speed at 32,768 tokens: **not measured**. Cost of a full run: **not known** until `seconds_per_token` is read.
- **Tech debt:** the known limits of the rule of #86 and the Thai answer lengths (#89) are rows in `docs/OPEN-WORK-LEDGER.md`.

## 2026-12-26 — Round 2g v2: translation before the filter, selection by taught text, a name leak closed (#78–#81)

- **The dataset to train on changed.** `data/processed_r2g_v2`: 1,939 examples, 18,598,310 tokens, 5,070 taught turns (3,974 with thinking). It replaces `data/processed_r2g`. Built from the branch `feat/80-dense-selection`; its code is on `main` since 2026-12-26 (PRs #76, #82, #83, `173c505`).
- **Stored translations are applied before `03` judges a session (#78, `8e1a99a`).** `05_translate_claude_thinking.py apply` replaces only the Thai thinking that `03` would blank (Opus 5.5 / Sonnet). Thai thinking of Fable 5.2 / Opus 5.6 is taught as written.
- **A short answer is judged without its tool declarations (#79, `14e6489`).** The 144 Opus 5.6 anchors reach the pool again; 109 are selected, in the `trivial` slice.
- **A tool-use example is selected by what it teaches for its size (#80, `7d338c0`, `44a0062`).** Thinking required, at least 0.3 taught characters per token, the best 10 per session, for every model. The first build of the day was 44.3M tokens with 45% in seven sessions; now the largest session is 1.6% and the seven largest 11%.
- **Examples are up to 32,768 tokens** (PR #65): 89.3% of the tokens sit in examples over 16,384, so training needs `--max-tokens 32768` and an A100 80 GB. Peak memory and speed at that length: **not measured** (the probe was asked for on 2026-12-26; no VM was available).
- **A private name no longer survives after `\b` (#81, `c9e7570`).** The last check before training found the user name 10 times in 5 examples; after the fix and a rebuild, 0.
- **Tech debt:** comments in `configs/filter_rules.yaml` that describe older rules wait for the next rebuild (the manifest records the file's hash); `left_out` does not count examples removed by the single-step cap or as near copies (43 tool-use examples); the residual gaps of the name replacement and the unmeasured items are rows in `docs/OPEN-WORK-LEDGER.md`.

## 2026-12-25 — Claude and Gemini 4 only (PRs #58–#71)

- **GPT is no longer a teacher (#57, PR #58 `b75560e`).** `codex` and `opencode` are disabled and `gpt-*` is denied. Fable 5.2 and Opus 5.6 carry weight 2.0, and their Thai prose is allowed by model.
- **`examples.max_tokens` is 32,768 (#64, PR #65 `f404da6`)**, and every `mcp__*` call of Claude is context only (#68, PR #69 `432a8a5`).
- The other merges of the day are listed in `DONE.md`.

## 2026-12-24 — Merge rounding and eval diagnostics (#12, #16)

- **Merged GGUF serves a step-sized adapter change (#12).** `train/merge_lora_gguf.py:21` (`round_q8`, commit `8ee54f5`) replaces nearest-step Q8_0 rounding with stochastic rounding; nearest kept 8–36% of the first trained adapter, stochastic keeps 99–100%, with ~0.5% weight noise. Only Q8_0 tensors are accepted. Full record: `docs/reports/2026-12-24-merge-rounding.md`.
- **Evaluation reports the failure modes the eight criteria missed (#16).** `eval/harness_eval.py` (commit `1f4d342`) adds thinking chars before read-only lookups (median / p90 / max), thinking-to-visible ratio, max single-turn thinking chars and output tokens (from API usage), unverified completion claims, identical retries after a failed call, and Latin-extended leaks in Thai replies. `python -m pytest -q` → 275 passed. Not yet measured on Round 2; base result is on issue #16.
- **Tech debt:** `docs/OPEN-WORK-LEDGER.md` and the dated `DONE.md` entries for #12/#13/#16 are still due at close-out; the `BLOAT_THINK_CHARS` follow-up in `docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md` is deferred until Round 2 is measured.
