# MinosFT — Bug & Engineering Case Catalog (War Stories)

> Curated catalog of notable bugs and engineering cases. Each entry:
> **symptom → root cause → fix → the lesson**. Sourced from the dev log, the system-impact
> report, memory notes, and git history.

## ⭐ Top Cases
| # | Case | The concept it demonstrates |
|---|---|---|
| 1 | [Claude dedup dropped thinking and parallel calls (#6)](#1-claude-dedup-dropped-thinking-and-parallel-calls-6) | A fixture that models an assumed log format cannot catch a bug in that assumption |
| 2 | [Nearest-step Q8_0 merge dropped the first trained adapter (#12)](#2-nearest-step-q8_0-merge-dropped-the-first-trained-adapter-12) | A test whose input is larger than the quantization step cannot see a step-sized update disappear |

## 1. Claude dedup dropped thinking and parallel calls (#6)

- **Symptom:** normalized `claude` records had 0 parallel tool-call turns and 2 non-empty thinking turns, while raw logs held 3,520 parallel messages and 2,248 thinking blocks.
- **Root cause:** the first pass of `normalize_claude_file` (`scripts/02_redact_normalize.py`) replaced a message's stored blocks whenever a later record shared its `message.id`. It assumed cumulative chunks; 96,400 of 96,401 real records hold exactly one block.
- **Fix:** append unseen blocks instead of replacing them.
- **Validation:** the new regression test failed before the fix and passes after it. On all 647 local Claude files: 3,521 parallel turns, 2,226 thinking turns, 49,281 tool calls, and 0 records with unpaired tool calls.
- **Lesson:** take fixture shapes from real logs, and compare per-block counts between raw input and output before trusting a normalizer.

## 2. Nearest-step Q8_0 merge dropped the first trained adapter (#12)

- **Symptom:** after merging the first Round 1 LoRA adapter into `UD-Q4_K_XL`, `change_kept` was only 8–36% (medians per matrix type). The merged file loaded and checked out, but behaved like the base model; the adapter itself was fine.
- **Root cause:** `train/merge_lora_gguf.py::merge` wrote `quantize(old + delta, t.tensor_type)` (round to nearest). Q8_0 base weights already sit on their quantization steps and the adapter change is about 0.2% of the weight norm, so for most elements `|delta| < step/2` and nearest rounding returns the old value. Only crossings and blocks whose maximum changed kept part of the update.
- **Fix:** `8ee54f5` — `round_q8()` (`train/merge_lora_gguf.py:21`) applies stochastic rounding: up or down at random with probability given by distance to the step, reusing the block's old fp16 step while the new maximum fits; non-Q8_0 tensors are refused. The report adds `change_kept`, `rounding_vs_change`, `noise_on_adapter_inputs`.
- **Validation:** new test `test_a_change_smaller_than_the_rounding_step_survives` (`tests/test_merge_lora_gguf.py:65`); `tests/test_merge_lora_gguf.py` + `tests/test_chat_mask.py` → 15 passed. On the fixture, nearest kept 34.6% and stochastic 101.0% of the change. On the real adapter: 8–36% before, 99–100% after (noise ~0.5% of weights, ~0.23 of the change along adapter inputs). Round 1 replay at temperature 0: 0 loop cut-offs for the original, 2 from rounding noise alone, 7/16 for the adapter at half/full strength; at temperature 1.0 the full adapter had 0.
- **Lesson:** when folding a small update into already-quantized weights, measure what fraction of the update survived in the file; a round-trip quantize is not an identity on a step-sized change. Full record: `docs/reports/2026-12-24-merge-rounding.md`.
