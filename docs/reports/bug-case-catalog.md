# MinosFT — Bug & Engineering Case Catalog (War Stories)

> Curated catalog of notable bugs and engineering cases. Each entry:
> **symptom → root cause → fix → the lesson**. Sourced from the dev log, the system-impact
> report, memory notes, and git history.

## ⭐ Top Cases
| # | Case | The concept it demonstrates |
|---|---|---|
| 1 | [Claude dedup dropped thinking and parallel calls (#6)](#1-claude-dedup-dropped-thinking-and-parallel-calls-6) | A fixture that models an assumed log format cannot catch a bug in that assumption |
| 2 | [Nearest-step Q8_0 merge dropped the first trained adapter (#12)](#2-nearest-step-q8_0-merge-dropped-the-first-trained-adapter-12) | A test whose input is larger than the quantization step cannot see a step-sized update disappear |
| 3 | [A private name survived inside a leak scanner's own pattern (#81)](#3-a-private-name-survived-inside-a-leak-scanners-own-pattern-81) | A word-boundary rule on escaped text reads the escape letter as part of the word |
| 4 | [The same redaction gap stayed open in the stage before (#88)](#4-the-same-redaction-gap-stayed-open-in-the-stage-before-88) | A fix made where the bug was seen leaves every other copy of the same list as it was |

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

## 3. A private name survived inside a leak scanner's own pattern (#81)

- **Symptom:** the last check before training found the user's Windows user name 10 times in 5 examples of `data/processed_r2g_v2`, 2 of them in taught turns. Every hit was in the source of a leak scanner that an earlier session had written, in the form `\bNAME\b`.
- **Root cause:** two things together. The name by itself was missing from the local, git-ignored `data/private_names.txt`. And the rule for a short name in `_pseudonyms()` (`scripts/03_filter_rebalance.py`) asks for no letter or digit before the name, with an exception for the escapes `\n`, `\r`, `\t`; in `\bNAME` the character before the name is the `b` of the escape, so the rule read it as part of a word.
- **Fix:** `c9e7570` adds `b` to the escapes the rule accepts before a short name, and the name was added to the local names file.
- **Validation:** `test_a_short_private_name_inside_a_pattern_is_replaced` failed before the fix (the name was still in the output) and passes after it; with the character class changed back the test fails again. After a rebuild, a scan of the set for every listed name without word boundaries gives 0 hits.
- **Lesson:** scan the built set for each private name as a plain substring, not with the rule that did the replacing: a check that shares the rule's blind spot cannot see what the rule missed. The residual gaps (a name glued to a letter or digit, other escapes) are a row in `docs/OPEN-WORK-LEDGER.md`.

## 4. The same redaction gap stayed open in the stage before (#88)

- **Symptom:** none in a run. A fact check of a document found that `scripts/02_redact_normalize.py` did not replace the OS user name, a token or an email right after the `\b` of a quoted regular expression, although the document said it did.
- **Root cause:** the start shared by five rules of `02` accepted the escapes `\n`, `\r`, `\t` and `\uXXXX` before a value and not `\b`. Case 3 had fixed this in `03` two commits of work earlier; `02` keeps its own copy of the list of escapes, and that copy was not changed.
- **Fix:** `6d38db1` adds `b` to the list in `02` (pull request #90).
- **Validation:** `test_a_name_or_a_token_right_after_a_literal_backslash_b_is_redacted` failed first with the name in place and 0 hits. The built set `data/processed_r2g_v3` holds the user name 0 times and no token of a known format. The normalized files were not rebuilt.
- **Lesson:** after fixing a list in one place, search for the same list in the others (`rg 'nrt' scripts/` shows both). Full record: `2026-12-26-redaction-after-word-boundary-escape.md`.
