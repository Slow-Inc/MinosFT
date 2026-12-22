# MinosFT — Bug & Engineering Case Catalog (War Stories)

> Curated catalog of notable bugs and engineering cases. Each entry:
> **symptom → root cause → fix → the lesson**. Sourced from the dev log, the system-impact
> report, memory notes, and git history.

## ⭐ Top Cases
| # | Case | The concept it demonstrates |
|---|---|---|
| 1 | [Claude dedup dropped thinking and parallel calls (#6)](#1-claude-dedup-dropped-thinking-and-parallel-calls-6) | A fixture that models an assumed log format cannot catch a bug in that assumption |

## 1. Claude dedup dropped thinking and parallel calls (#6)

- **Symptom:** normalized `claude` records had 0 parallel tool-call turns and 2 non-empty thinking turns, while raw logs held 3,520 parallel messages and 2,248 thinking blocks.
- **Root cause:** the first pass of `normalize_claude_file` (`scripts/02_redact_normalize.py`) replaced a message's stored blocks whenever a later record shared its `message.id`. It assumed cumulative chunks; 96,400 of 96,401 real records hold exactly one block.
- **Fix:** append unseen blocks instead of replacing them.
- **Validation:** the new regression test failed before the fix and passes after it. On all 647 local Claude files: 3,521 parallel turns, 2,226 thinking turns, 49,281 tool calls, and 0 records with unpaired tool calls.
- **Lesson:** take fixture shapes from real logs, and compare per-block counts between raw input and output before trusting a normalizer.
