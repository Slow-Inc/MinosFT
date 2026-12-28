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
| `2026-12-28-stage3b-multimodal-judge-bakeoff.md` | SNAPSHOT | 9-model × 4-visual-style Flash multimodal Judge bake-off selecting `opencode-go/muse-ember-1.1` (`11/11`, `24s/turn`, `~$14.5/4,682 turns`) for Stage 3B |
| [2026-12-28-v5.1-code-review-scrutinize.md](2026-12-28-v5.1-code-review-scrutinize.md) | SNAPSHOT | Pre-training code review + scrutinize of v5/v5.1: incomplete accepted corpus, retry/verification traps, CUDA skew, causal drift, SAD memory risk, provenance/telemetry gaps — NO-GO |
| [2026-12-28-v5-pre-train-scrutinize-audit.md](2026-12-28-v5-pre-train-scrutinize-audit.md) | SNAPSHOT | 3-way Gemini Neon (XHigh) `/scrutinize` audit across Training/GPU runtime, Distillation/Rebalance pipeline, and Forensic live dataset artifacts (10 Blockers, phased fix plan, Go/No-Go checklist) |
| [2026-12-28-v5-trial-build-review.md](2026-12-28-v5-trial-build-review.md) | SNAPSHOT | Code review + scrutinize of v5/v5.1 from a real trial build (`apply` → `03` → `check_dataset`): 55% of taught thinking still original, short thoughts inflated 6.6×, context thinking dropped by the 400-character rule, SAD loss memory and weighting, router patch void under autocast |
| [2026-12-28-qwen4-behavior-dataset-adjustment.md](2026-12-28-qwen4-behavior-dataset-adjustment.md) | SNAPSHOT | Qwen4-35B Deepseek Harness audit (10 sessions / 661 steps) vs all local Claude logs, verified external claims, and the adjusted v5 dataset policy/build: rewrite-only teaching for summarised teachers, routine read-only thinking budget, no empty `<think></think>` in thinking-mode context, concise thinking taught at high |
| `survey-manifest/README.md` | LIVING | Provenance cache index so future scans skip unchanged sources |
