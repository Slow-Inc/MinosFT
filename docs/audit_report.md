# Multi-Source Log Audit Report

> Generated: `2026-12-22 12:41 UTC` by `scripts/01_audit_logs.py` (read-only streaming audit).
> Privacy guarantee: logical source names and aggregate metrics only — no local filesystem paths, raw log lines, or secrets.

## 1. Source Summary

| Source | Weight | Files | Size (MB) | Allowed Turns | Excluded Turns | Tool Calls | Tool Errors | Recovery Sessions |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `antigravity` | 2.00 | 77 | 38.27 | 2,952 | 2,552 | 3,896 | 29 | 4 |
| `claude` | 1.50 | 646 | 1748.86 | 96,015 | 360 | 51,158 | 1,380 | 302 |
| `codex` | 1.00 | 685 | 1048.09 | 1,548 | 88 | 21,263 | 103 | 5 |
| `opencode` | 1.00 | 1 | 1658.62 | 161 | 12,138 | 267 | 9 | 3 |
| **Total** | — | **1,409** | **4493.84** | **100,676** | **15,138** | **76,584** | **1,521** | **314** |

*Note: `gemini_cli` is intentionally disabled in `configs/filter_rules.yaml` (all 5,102 local files are `a2a-serv` metadata with 0 chat sessions).*

## 2. Reasoning Quality & Bloat Metrics

| Source | Thinking w/ Text | Thinking Empty | Avg Thinking Chars | Redundant Loop Turns | Redundant Tool Calls | `tool_result` > 20k | Base64 Blocks | Compact Markers |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `antigravity` | 1,430 | 1,522 | 635 | 2 (0.1%) | 46 | 169 | 1 | 0 |
| `claude` | 2,245 | 29,591 | 169 | 0 (0.0%) | 1,888 | 643 | 181 | 187 |
| `codex` | 2,274 | 24,373 | 86 | 0 (0.0%) | 677 | 2,255 | 0 | 0 |
| `opencode` | 285 | 30 | 83 | 0 (0.0%) | 1 | 14 | 0 | 0 |

## 3. Allowed vs. Excluded Model Breakdown

### `antigravity`

- **Allowed models:** `gemini-4-neon-medium` (2,525), `gemini-4-neon-xhigh` (301), `gemini-4-neon-high` (77), `gemini-4-hydrogen-tiered-xhigh` (26), `gemini-helium-high` (23)
- **Excluded models:** `unknown` (2,552)

### `claude`

- **Allowed models:** `claude-opus-5-5` (90,368), `claude-sonnet-5-5` (5,007), `claude-opus-5-6` (360), `claude-sonnet-5-6` (266), `claude-opus-4-8` (14)
- **Excluded models:** `claude-haiku-5-5` (159), `<synthetic>` (157), `claude-fable-5-2` (44)

### `codex`

- **Allowed models:** `gpt-5.6-sol` (560), `gpt-5.6-luna` (399), `gpt-6.1-sol` (262), `gpt-6-astra` (194), `gpt-6-sol` (106), `gpt-6-luna` (14), `gpt-5.6-terra` (12), `gpt-5.6-nonexistent-xyz` (1)
- **Excluded models:** `gpt-5.5` (55), `codex-auto-review` (19), `definitely-not-a-real-model-zk79` (7), `chatgpt-web/high` (4), `definitely-not-a-real-model-zk79a99` (1), `gpt-5.3-codex` (1), `GPT 5.6 Sol` (1)

### `opencode`

- **Allowed models:** `gpt-5.6-sol` (116), `gpt-5.6-luna` (45)
- **Excluded models:** `deepseek-v4.1-flash` (5,047), `glm-5.3-flash` (2,263), `deepseek-v4-flash` (1,865), `space-bunny-free` (888), `qwen3.8-27b-fp8` (663), `qwen38` (423), `Qwen3.8-Flash-Next-Strata` (373), `muse-spark-1.3-contributor` (354), `qwen3.6-35b-a3b` (78), `muse-spark-1.3-contributor-free` (65)

## 4. Top MCP Tools Observed (`mcp__*`)

| MCP Tool | Call Count |
| :--- | ---: |
| `mcp__claude-in-chrome__computer` | 157 |
| `mcp__claude_ai_Hugging_Face__hf_fs` | 86 |
| `mcp__claude-in-chrome__find` | 52 |
| `mcp__claude_ai_Hugging_Face__hub_repo_details` | 19 |
| `mcp__claude-in-chrome__get_page_text` | 18 |
| `mcp__claude-in-chrome__navigate` | 13 |
| `mcp__claude-in-chrome__read_page` | 6 |
| `mcp__claude-in-chrome__tabs_context_mcp` | 5 |
| `mcp__claude-in-chrome__javascript_tool` | 4 |
| `mcp__claude-in-chrome__tabs_close_mcp` | 3 |
| `mcp__claude-in-chrome__select_browser` | 1 |

## 5. Filtering Policy Snapshot (`configs/filter_rules.yaml`)

- **Global model denylist:** `deepseek*`, `glm*`, `*glm*`, `qwen3.8*`, `qwen38*`, `space-bunny*`, `muse-spark*`, `kimi*`, `gemini-1*`, `gemini-2*`, `gemini-3*`, `<synthetic>`, `<unknown>`
- **Max thinking chars:** `None` (no flat cap — long progressive plans preserved)
- **Loop detection thresholds:** `max_self_check_markers_per_1k_chars=2.5`, `min_unique_4gram_ratio=0.55`, `min_chars_for_loop_check=300`
- **Tool result truncation cap:** `20,000` chars (head/tail + error lines)
