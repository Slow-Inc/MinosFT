# Post-mortem: `02` did not redact a value right after the `\b` of a quoted regular expression (#88)

**Summary.** `scripts/02_redact_normalize.py` left the OS user name, a token or an email in place when the value stood right after the two characters `\b`, as it does in the quoted source of a regular expression (`re.compile(r'\bNAME\b')`). The start of five redaction rules asked for a word boundary and listed the escapes `\n`, `\r`, `\t` and `\uXXXX` as exceptions; `\b` was not in the list. `6d38db1` adds it (merged in `fa38216`, pull request #90). No leak from this gap was found in the built set. Issue #88, owner: the data pipeline.

## Symptom

No failing run. The gap was read from the code on 2026-12-26: the remote collection guide said that `02` replaces the user name after `\b`, and a fact check of that sentence against `scripts/02_redact_normalize.py` found that it did not. Reproduced with `redact_text()`: for the text `re.compile(r'\b<user name>\b')` the name came back unchanged and the hit count was 0.

## Root cause

`_START = rf"(?:\b|{_ESCAPED})"` is the start of the rules, and `_ESCAPED` was `(?<=\\[nrt])|(?<=\\u[0-9a-fA-F]{4})` (`scripts/02_redact_normalize.py:49-50`). A regular-expression `\b` matches only between a word character and a non-word character. In the text `\bNAME` the character before the name is the letter `b` of the escape, a word character, so there is no boundary there; and the look-behind accepted a backslash followed by `n`, `r` or `t`, not by `b`. Neither alternative matched, so the rule never started at the name.

Five patterns share that start: the `Bearer` rule (`:80`), the token formats (`:97`), the two email rules (`:116`, `:125`) and `LOCAL_USER_RE` (`:153`).

The same class of bug had been fixed two commits of work earlier, in another file: `c9e7570` (#81) added `b` to the escapes that the short-name rule of `_pseudonyms()` accepts (`scripts/03_filter_rebalance.py:174`). The two files each keep their own copy of the list of escapes, and only the copy in `03` was changed.

## Why it produced no visible symptom

`03` runs after `02`, and since #81 its private-names pass replaces a listed name after `\b`. The OS user name was added to the local names file in #81, so the one case seen in real data was caught one stage later. A token or an email after `\b` had no such second rule. A scan of `data/processed_r2g_v3` for the token formats found none; an email right after `\b` was not scanned for by itself.

## Fix

`6d38db1`: `_ESCAPED` is `(?<=\\[bnrt])|(?<=\\u[0-9a-fA-F]{4})`. The value is replaced from its first character, so the backslash and the `b` stay and escaped text keeps its shape. This addresses the cause for all five patterns, because they take the start from the one definition.

## How it was found

By a reader that had not written the text: the document sync of #84 was checked line by line against the code, and the sentence about `02` was one of nine wrong statements. Not by a test and not by a scan of the data: the scan of the built set uses the names file and found nothing, because `03` had already covered the one real case.

## Why it slipped through

An incomplete earlier fix. #81 fixed the rule where the leak was seen and did not look for the same list elsewhere: `rg 'nrt' scripts/` shows both copies. No test of `02` put a value after `\b`.

## Validation

- `test_a_name_or_a_token_right_after_a_literal_backslash_b_is_redacted` (`tests/test_redact_normalize.py:906`) failed before the change with the name left in place and 0 hits, and passes after it. It also checks that the same letters inside a longer word are not changed, and that a token after `\b` is redacted.
- `python -m pytest tests/ -q`: 427 passed, 1 skipped.
- `data/processed_r2g_v3`: the user name and the home path 0 times; a scan for the token formats that asks for no word boundary before them gave 33 hits, all inside the words `grotesk`, `mask` and `desk`.
- `/security-review` compared the old and the new pattern on generated strings: `LOCAL_USER_RE` only matches more. For the other four it found one contrived case that matches less: two secrets joined with no separator right after `\b`, where the new earlier match can displace an overlapping later one. The same displacement exists on `main` after a space or a quote.
- Not done: the normalized files under `data/interim/` were not rebuilt with the fix. Only the built set was scanned.

## Action items

- The list of escapes is written twice (`scripts/02_redact_normalize.py:49`, `scripts/03_filter_rebalance.py:174`). One definition for both is a row in `docs/OPEN-WORK-LEDGER.md`; no issue yet.
- Other escapes before a value (`\f`, `\v`, `\x..`) are not covered in either file: the same ledger row.
- The normalized files are rebuilt with the fix at the next rebuild of the set.
