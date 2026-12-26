# docs/reports — index & status

Engineering reports, registers, post-mortems, and scan provenance caches. Status: `LIVING` = keep current · `SNAPSHOT` = point-in-time (don't edit, add new) · `ARCHIVED` = superseded · `TEMPLATE`.

> **Start here:** `../OPEN-WORK-LEDGER.md` for all open work; `survey-manifest/README.md` before re-scanning previously inspected files or issues.

| File | Status | What it is |
|------|--------|-----------|
| `system-impact-report.md` | LIVING | Curated register of changes affecting the running pipeline/system and tech debt |
| `bug-case-catalog.md` | LIVING | Curated war-story catalog (symptom → root cause → fix → lesson) |
| `2026-12-24-base-qwen4-dsh-diagnosis.md` | SNAPSHOT | Base `Qwen4-35B-A3B` failure modes on Deepseek Harness and the metric blind spots they exposed |
| `2026-12-24-merge-rounding.md` | SNAPSHOT | Post-mortem: nearest-step Q8_0 merge dropped the first trained adapter (#12) |
| `2026-12-26-redaction-after-word-boundary-escape.md` | SNAPSHOT | Post-mortem: `02` did not redact a value right after the `\b` of a quoted regular expression (#88) |
| `2026-12-26-path-list-masking.md` | SNAPSHOT | Post-mortem: `02` masked only the first path of a list of paths, and no path with sed-escaped separators (#98) |
| `2026-12-26-probe-stack-and-collator.md` | SNAPSHOT | Post-mortem: the training loader for pictures could not have run on the rented machine: transformers pin, processor call, `mm_token_type_ids`, and a local tokenizer that is not the model's (#100) |
| `2026-12-27-round-2g-run-h100-nvl.md` | SNAPSHOT | Run record: Round 2g v4 trained for one epoch on an H100 NVL, the merge of its adapter, and the probe speed that was a compile time (#100, #106) |
| `survey-manifest/README.md` | LIVING | Provenance cache index so future scans skip unchanged sources |
