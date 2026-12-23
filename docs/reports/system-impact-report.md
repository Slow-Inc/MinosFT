# MinosFT — System-Impact Change & Tech-Debt Report

> Curated, report-level record of changes that **affect the running system** plus the
> **tech-debt register**. Audience: team / stakeholders / status reports. Append a dated
> section per significant batch; keep entries terse + linkable. Write "not measured" / "N/A"
> honestly — never fabricate numbers.

## 2026-12-24 — Merge rounding and eval diagnostics (#12, #16)

- **Merged GGUF serves a step-sized adapter change (#12).** `train/merge_lora_gguf.py:21` (`round_q8`, commit `8ee54f5`) replaces nearest-step Q8_0 rounding with stochastic rounding; nearest kept 8–36% of the first trained adapter, stochastic keeps 99–100%, with ~0.5% weight noise. Only Q8_0 tensors are accepted. Full record: `docs/reports/2026-12-24-merge-rounding.md`.
- **Evaluation reports the failure modes the eight criteria missed (#16).** `eval/harness_eval.py` (commit `1f4d342`) adds thinking chars before read-only lookups (median / p90 / max), thinking-to-visible ratio, max single-turn thinking chars and output tokens (from API usage), unverified completion claims, identical retries after a failed call, and Latin-extended leaks in Thai replies. `python -m pytest -q` → 275 passed. Not yet measured on Round 2; base result is on issue #16.
- **Tech debt:** `docs/OPEN-WORK-LEDGER.md` and the dated `DONE.md` entries for #12/#13/#16 are still due at close-out; the `BLOAT_THINK_CHARS` follow-up in `docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md` is deferred until Round 2 is measured.
