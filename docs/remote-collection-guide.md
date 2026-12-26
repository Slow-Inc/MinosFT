# Remote Log Collection & Export Guide (MinosFT)

A self-contained, copy-paste-ready protocol you can hand directly to an AI coding agent on **another machine** (Windows, macOS, or Linux) to discover, filter, redact, audit, and package agent session logs for MinosFT — outputting `.jsonl.zst` + `manifest.json` files that drop straight into `MinosFT/data/interim/`.

> **Safety invariant:** All source log discovery and reading must be **strictly read-only** (never mutate, delete, or move original session files; open SQLite databases with `?mode=ro`). Never copy unredacted logs off the machine.

---

## Quick Usage (Copy-Paste Prompt for the Remote Agent)

Paste everything inside the fenced block below to the AI coding agent on the remote machine:

````markdown
You are collecting, filtering, redacting, and packaging AI coding agent session logs for **MinosFT** (a LoRA SFT / optional DPO distillation pipeline for `Qwen4-35B-A3B`).

Follow this 5-step protocol strictly in order:
1. **Step 1 — Read-only Discovery:** Scan the machine for agent session logs (Claude and Gemini 4; GPT sources such as Codex and OpenCode are counted in the inventory but never exported, since MinosFT dropped GPT on 2026-12-25) without modifying any source files. Open any SQLite DB with `?mode=ro`.
2. **Step 2 — Report Inventory & Confirm:** Before writing any export, print a concise table of discovered sources, file counts, total sizes (MB), observed model names, and which sources/models you will include vs. skip. Wait for human confirmation if unknown agents/models appear.
3. **Step 3 — Filter, Redact & Normalize:** Apply the exact MinosFT model allowlist/denylist, Thai Prose Source Policy, CJK leakage filter, progressive reasoning loop filter, tool-result truncation (20,000 chars), tool_call/tool_result pairing, secret/path/username redaction, and emit the exact Qwen4-compatible JSONL schema below (plus optional separate `rejected.jsonl.zst` if `.dsh` failure traces exist).
4. **Step 4 — Mandatory Privacy & Quality Audit:** Run the automated Python verification script below on the exported JSONL **before** compressing/transferring. If ANY check reports a leak (> 0), fix the redactor and re-run until every leak counter is **0**.
5. **Step 5 — Package for Transfer:** Compress the SFT export with `zstandard` into `remote_<machine_label>_normalized.jsonl.zst`, keep `remote_<machine_label>_manifest.json` alongside it (plus optional `remote_<machine_label>_rejected.jsonl.zst`), compute SHA-256 checksums, and report the final file list and manifest summary. Do NOT commit any exported files to Git.
````

---

## Step 1 — Multi-OS Discovery Checklist (Read-Only)

Expand `~` to the current user's home directory (`%USERPROFILE%` on Windows, `$HOME` on macOS/Linux). Record **only** aggregate counts and model names during discovery.

### Core Teacher Sources (Priority)

| Family | Agent / Tool | Default Paths (Windows / macOS / Linux) | Format & Schema Notes |
| :--- | :--- | :--- | :--- |
| **Gemini** | **Antigravity** (`antigravity`) | `~/.gemini/antigravity/brain/*/` | Prefer `transcript_full.jsonl` over `transcript.jsonl` per folder. Assistant turns = `PLANNER_RESPONSE`; user turns = `USER_INPUT` / `USER_EXPLICIT`; tool outputs live in `output`/`result`/`content`/`error` across non-meta step types (skip `SYSTEM_MESSAGE`, `CHECKPOINT`, `CONVERSATION_HISTORY`, `EPHEMERAL_MESSAGE`, `TASK_BOUNDARY`). Pair tool outputs FIFO with preceding `PLANNER_RESPONSE` `tool_calls`. |
| **Gemini** | **Gemini CLI** *(usually skip)* | `~/.gemini/tmp/` | **WARNING:** Check contents before reading! Many installs contain thousands of `a2a-serv` heartbeat/metadata JSON files with **0 chat sessions**. Skip any file that lacks real user/assistant conversation turns. |
| **GPT** *(report only, do not export)* | **Codex CLI** (`codex`) | `~/.codex/sessions/` | `.jsonl.zst` (decompress with `zstandard`) and `.jsonl`. Model in `turn_context.payload.model`; turns in `response_item` (`message`, `reasoning`, `function_call`/`custom_tool_call`, `function_call_output`/`custom_tool_call_output`). |
| **GPT** *(report only, do not export)* | **OpenCode** (`opencode`) | Linux/macOS: `~/.local/share/opencode/opencode.db`<br>Windows: `%USERPROFILE%\.local\share\opencode\opencode.db` or `%APPDATA%\opencode\opencode.db` | SQLite — **MUST open with `sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)`**. Read `message` and `part` tables (`ORDER BY rowid`). Check `session_v2`/`session_message`/`session_part` **only** to report whether any new GPT-5.6/6, Claude, or Gemini 4 sessions exist outside legacy `message`/`part`. |
| **Claude** | **Claude Code** (`claude`) | `~/.claude/projects/` | Recursive `*.jsonl` (skip `file-history/`, `history.jsonl`, `plugins/`). **CRITICAL:** Streaming JSONL emits multiple assistant lines sharing the same `message.id` — deduplicate/merge by `message.id` before assembling `<think>`, text, and parallel `tool_use` blocks. |

### Other Coding Agents (Discover, Report & Include Only Allowed Frontier Teachers)

If any of these exist on the remote machine, inspect read-only and report file count, total MB, date range, and **model IDs** in Step 2:

| Agent / Tool | Common Paths to Check | Inclusion Rule |
| :--- | :--- | :--- |
| **Cursor** | macOS: `~/Library/Application Support/Cursor/User/globalStorage/state.vscdb`<br>Windows: `%APPDATA%\Cursor\User\globalStorage\state.vscdb`<br>Linux: `~/.config/Cursor/User/globalStorage/state.vscdb` | Open `?mode=ro`. Include only if model ID is explicitly verified in allowlist below (never assume unknown models). |
| **Cline / Roo Code** | VS Code `globalStorage/saoudrizwan.claude-dev/tasks/` or `rooveterinaryinc.roo-cline/tasks/` (macOS/Windows/Linux under VS Code User dir) | Inspect `api_conversation_history.json` + task metadata for explicit model ID. |
| **Aider** | `.aider.chat.history.md` inside project repos (skip unless structured tool calls + model ID are verified) | Usually markdown-only without tool schemas; report count only unless full model/tool logs exist. |
| **OpenHands / Goose / Zed / Continue** | `~/.openhands/`, `~/.config/goose/`, `~/.local/share/goose/`, `~/.config/zed/`, `~/.continue/sessions/` | Include only structured conversations whose **explicit model ID** passes the allowlist below. |
| **DeepSeek Harness** *(DPO rejected only!)* | `~/.dsh/sessions/` (`.zstd` files) | **NEVER mix into the SFT export.** If present, optionally export high-signal failure traces (`Qwen4-35B-A3B`, `Qwen3.8`, `DeepSeek` overthinking loops `> 2.5` markers/1k chars or CJK leaks) into a **separate** `remote_<machine_label>_rejected.jsonl.zst`. |

---

## Step 2 — Inventory Report Template (Before Exporting)

Report this table before running the export:

```text
Source        | Exists | Files | Size (MB) | Date Range              | Models Observed (allowed vs excluded) | Action
--------------+--------+-------+-----------+-------------------------+---------------------------------------+--------
antigravity   | yes/no | ...   | ...       | YYYY-MM-DD..YYYY-MM-DD  | ...                                   | include
claude        | yes/no | ...   | ...       | YYYY-MM-DD..YYYY-MM-DD  | ...                                   | include (Thai prose: Fable 5.2 / Opus 5.6 only)
codex         | yes/no | ...   | ...       | YYYY-MM-DD..YYYY-MM-DD  | ...                                   | skip (GPT dropped)
opencode      | yes/no | ...   | ...       | YYYY-MM-DD..YYYY-MM-DD  | ...                                   | skip (GPT dropped)
gemini_cli    | yes/no | ...   | ...       | ...                     | a2a-serv metadata / real chats        | skip/review
other_agents  | ...    | ...   | ...       | ...                     | ...                                   | confirm
dsh_rejected  | yes/no | ...   | ...       | ...                     | Qwen4 / DeepSeek / Qwen3.8 failures   | separate rejected.jsonl.zst
```

---

## Step 3 — Exact MinosFT Quality, Model & Language Rules

Match `configs/filter_rules.yaml` **verbatim**. Where the body of ADR 0001 differs, the YAML and the ADR's amendments are current.

### 3.1 Model Allowlist, Tier Weights & Global Denylist

Case-insensitive glob matching (`fnmatch`). Check **global denylist FIRST** — if a model matches any denied pattern, drop it immediately regardless of source.

- **Global Model Denylist (PERMANENTLY EXCLUDED):**
  - `deepseek*`
  - `glm*`, `*glm*`
  - `qwen3.8*`, `qwen38*`
  - `gpt-*` *(every GPT model, whatever agent ran it; dropped 2026-12-25)*
  - `space-bunny*`, `muse-spark*`, `kimi*`
  - `gemini-1*`, `gemini-2*`, `gemini-3*` *(language-only exception: see 3.2)*
  - `<synthetic>`, `<unknown>`, empty/null model IDs

- **Allowed Teachers & Effective Weights (`source_weight * model_tier_weight`):**

| Source | `rebalance_weight` | Allowed Model Patterns | Tier Weights (`model_weights`) |
| :--- | ---: | :--- | :--- |
| `antigravity` | `2.0` | `gemini-4-*`, `gemini-helium-*` | `gemini-4-neon-*` / `gemini-4-argon-*`: **`1.5`** > `gemini-helium-*` / `gemini-4-helium-*`: **`1.0`** > `gemini-4-hydrogen-*`: **`0.6`** |
| `claude` | `1.5` | `claude-fable-*`, `claude-opus-*`, `claude-sonnet-*` | `claude-fable-*`: **`2.0`**; `claude-opus-5-6*`: **`2.0`**; other Opus and Sonnet: `1.0` (project weights applied downstream during rebalancing) |
| `codex`, `opencode` | — | none (`enabled: false`) | Disabled: do not export |

*(If another agent discovered in Step 1 contains verified `claude-fable-*`, `claude-opus-*`, `claude-sonnet-*`, `gemini-4-*`, or `gemini-helium-*` turns, tag `metadata.source` with that agent's short lowercase name — e.g. `cursor`, `cline` — and apply the matching model weight and Thai Prose Source Policy below.)*

### 3.2 Thai Prose Source Policy

- **Natural Thai assistant prose (`[\u0E00-\u0E7F]`) is allowed from Gemini 4 (`antigravity` — `gemini-4-*`, `gemini-helium-*`) and, by model, from `claude-fable-*` and `claude-opus-5-6*`.**
- **Drop Thai assistant prose from every other model**: the other Claude models (Opus 5.5, Sonnet, older) and any other source. Below, "other" means a turn that is neither Gemini 4 nor one of the two Claude models above.
  - If such an other assistant turn has **Thai prose AND no `tool_calls`**: **drop the turn** and increment `dropped_thai_prose[source]`.
  - If such an other assistant turn has **Thai prose WITH `tool_calls`**: **blank `content = ""`** and keep the English/code `tool_calls` (increment `dropped_thai_prose[source]`).
  - Keep pure English technical turns, tool calls, and error-recovery turns from all allowed sources.
- **Thinking (`reasoning_content`) that contains Thai is exported as it is, for every Claude model.** Do not drop, blank or translate it. MinosFT teaches it as written for `claude-fable-*` and `claude-opus-5-6*`, and replaces it with its own stored translation for the other Claude models.
- **Pre-4 Gemini (`gemini-1*`, `gemini-2*`, `gemini-3*`) is language-only (ADR 0002).** Keep a Thai or English answer of at least `200` chars when no tool was called since the user prompt. Emit it as its own prompt/answer record with no `tool_calls`, empty `reasoning_content`, `thinking_tier: null`, and `training_use: "language_only"`.

### 3.3 CJK Leakage Filter (`0%` target)

- Regex: `[\u4E00-\u9FFF\u3040-\u30FF\u1100-\u11FF\u3130-\u318F\uAC00-\uD7AF]` (Han, Kana and Hangul; `language_policy.cjk_leakage.cjk_regex`, #21).
- Check `f"{reasoning_content}\n{content}"` on every assistant turn.
- If CJK characters appear AND the most recent `user` prompt does **not** contain CJK characters, keep the assistant turn with `context_only: true`, so that it is shown but never taught, and increment `untaught_cjk_leakage` (#74). A language-only pair is dropped and counted as `dropped_cjk_leakage`.

### 3.4 Progressive Reasoning Loop Filter (NO Flat Length Cap)

- **`max_thinking_chars: null`** — **never** drop or truncate long progressive planning chains by raw character count.
- Trigger loop check **only** when `len(thinking) >= 300`:
  - `self_check_patterns`: `\bwait\b`, `\bactually\b`, `\bhold on\b`, `\bdouble[- ]?check\b`, `\bre[- ]?check\b`, `\bcheck again\b`, `\bwait a (?:second|moment)\b` (case-insensitive).
  - Drop turn (`dropped_redundant_loops += 1`) if `self_check_hits > 2.5 * max(len(thinking) / 1000, 1)` (a shorter thought counts as 1,000 characters, #72) **OR** `unique_4gram_ratio < 0.55` (computed on lowercased `\w+` tokens when `len(words) >= 4`).
- **Redundant consecutive tool calls:** drop a tool call if `(function.name, function.arguments)` is identical to the immediately preceding tool call (`dropped_redundant_tool_calls += 1`).

### 3.5 Noise Stripping, Truncation & Tool Pairing Integrity

- Drop telemetry/noise record types: `progress`, `file-history-snapshot`, `api-request-blob`, `api-request-shape`.
- Drop base64 image blocks (`type == "image"`, `source.type == "base64"`, or strings containing `data:image/...;base64,`).
- Truncate `tool_result` outputs **> `20,000` chars** using `head_tail_errors`: keep first `8,000` chars + extracted unique lines matching `(?:error|exception|traceback|failed|assert|exit code [1-9]|errno|fatal)` (budgeted inside the cap) + `\n...[TRUNCATED ERROR LINES]...\n` + last `8,000` chars, guaranteeing final length `<= 20,000`.
- **Strict conversation integrity:**
  - Every `role: "tool"` message MUST match an active `tool_call_id` from a **kept** preceding `assistant` turn (drop orphan `tool_result`s).
  - Strip trailing `assistant` turns with unanswered `tool_calls`, and strip any individual `tool_call` lacking a matching `role: "tool"` response.
  - Drop any conversation with `0` `user` messages or `0` `assistant` messages.

---

## Step 4 — Mandatory Redaction & Pre-Transfer Privacy Audit

### 4.1 Exact Redaction Rules (Run on ALL Text & Tool Arguments)

Apply in this exact order (matches `scripts/02_redact_normalize.py`):

1. **Secrets & API tokens:**
   - `Bearer <token>` (case-insensitive; the value has a digit or 20+ characters, so prose such as "Bearer authentication" stays) → `Bearer [REDACTED]`
   - Replace with `[REDACTED]`: `sk-…`, `sk_live_…`/`rk_live_…` (and `_test_`), `ghp_`/`gho_`/`ghu_`/`ghs_`/`ghr_…`, `github_pat_…`, `glpat-…`, `npm_…`, `AIza…`, `ya29.…`, `GOCSPX-…`, `hf_…`, `xox?-…`/`xapp-…`, `AKIA…`/`ASIA…`, `1//0…`, JWTs (`eyJ….eyJ….…`), and whole private key blocks (also encrypted, PGP, cut off, or printed with line numbers).
   - A value of 20+ characters with letters and digits assigned to a name ending in `api_key`, `access_key`, `secret_key`, `private_key`, `token`, `secret`, or `password`, or passed as `--token VALUE` → keep the name, replace the value.
   - Tool arguments that are a JSON string: parse them first, redact keys and values (a secret-named field counts as an assignment), then serialize again.
   - The password in `scheme://user:password@host` → `[REDACTED]`. Personal email addresses → `<EMAIL>`.
   - A key can directly follow a literal `\n`, `\r`, or `\t` in escaped text, where `\b` does not match. Copy `SECRET_PATTERNS` from `scripts/02_redact_normalize.py` if you have the repo; it is the source of truth.
2. **Personal filesystem paths** (normalize backslashes `\` to `/`; stop before escaped `\r`, `\n`, `\t`, quotes, or whitespace so adjacent paths are not swallowed):
   - `<drive>:\Users\<name>\...` or `<drive>:/Users/<name>/...` → `<WORKSPACE>/...`
   - `/Users/<name>/...` or `/home/<name>/...` → `<WORKSPACE>/...`
   - `<drive>:\Github\...` or `<drive>:/Github/...` → `<REPO>/...`
   - `<drive>--Users-<slug>` → `<WORKSPACE_SLUG>`
3. **Bare OS username:**
   - Case-insensitive `<os_username>` with no letter or digit on either side (for `Path.home().name` when length `>= 3`) → `<USER>`. Also replace it right after an escape in quoted text such as `\n`, `\t` or the `\b` of a regular expression, where a plain `\b` check does not match (#81). Here this guide asks for more than `02` does: `02` covers `\n`, `\r`, `\t` and `\uXXXX`, and the `\b` case is covered later, by the private names of `03`.
   - Also check hostname, email addresses (if private), and any extra drive/workspace usernames unique to the remote machine.

### 4.2 Required Verification Script (Must Report ALL Zeros Before Packaging)

Run this exact check on `remote_<machine_label>_normalized.jsonl` and paste its JSON output in your report:

```python
import json, os, re, sys
from pathlib import Path

jsonl_path = Path(sys.argv[1])
username = Path.home().name
thai_re = re.compile(r"[\u0E00-\u0E7F]")
cjk_re = re.compile(r"[\u4E00-\u9FFF\u3040-\u30FF\u1100-\u11FF\u3130-\u318F\uAC00-\uD7AF]")
thai_prose_models = re.compile(r"^(?:claude-fable-|claude-opus-5-6)", re.I)

leak_checks = {
    "win_user_path": re.compile(r"[A-Za-z]:(?:\\+|/)Users(?:\\+|/)(?!<)[^\\/\s\"'`]+", re.I),
    "posix_user_path": re.compile(r"(?<![A-Za-z0-9.])/(?:Users|home)/(?!<)[^/\s\"'`]+"),
    "github_path": re.compile(r"[A-Za-z]:(?:\\+|/)Github(?:\\+|/)", re.I),
    "sk_token": re.compile(r"\bsk-[A-Za-z0-9_\-]{10,}"),
    "gh_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"),
    "jwt": re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}"),
    "named_secret": re.compile(r"(?:(?:(?:api|access|secret|private)[_-]?key|token(?:[_-]?value)?|secret|password)\\{0,4}[\"']?\s{0,3}[:=]\s{0,3}|--(?:token|api-key|secret|password)\s)\\{0,4}[\"']?(?=[\w\-+/=]*[0-9])(?=[\w\-+/=]*[A-Za-z])[\w\-+/=]{20,}(?![\w\-+/=]|\.\w|\()", re.I),
    "personal_email": re.compile(r"@(?:gmail|hotmail|outlook|yahoo|icloud)\.com\b", re.I),
    "google_key": re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}"),
    "hf_token": re.compile(r"\bhf_[A-Za-z0-9]{20,}"),
    "slack_token": re.compile(r"\b(?:xox[a-z]|xapp)-[0-9A-Za-z\-]{10,}"),
    "aws_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----(?:\\+[nrt]|[\s\d→])*[A-Za-z0-9+/]{24}"),
    "bearer_raw": re.compile(r"\bBearer\s+(?=[A-Za-z\-._~+/]*[0-9]|[A-Za-z\-._~+/]{20})[A-Za-z0-9\-._~+/]{12,}", re.I),
    "base64_img": re.compile(r"data:image/[^;]+;base64,", re.I),
}
if username and len(username) >= 3:
    # No letter or digit on either side; an escape such as \n or the \b of a pattern may come right before it (#81)
    leak_checks["bare_username"] = re.compile(rf"(?:(?<![A-Za-z0-9])|(?<=\\[bnrt])){re.escape(username)}(?![A-Za-z0-9])", re.I)

leaks = {k: 0 for k in leak_checks}
username_anywhere = 0  # every occurrence, also inside a longer word: not a failure, but read each one
schema_issues = {
    "missing_user": 0, "missing_asst": 0,
    "unmatched_tool_calls": 0, "orphan_tool_msgs": 0,
    "thai_prose_from_other_models": 0, "cjk_leakage": 0,
}
records = 0
with jsonl_path.open("r", encoding="utf-8") as fh:
    for line in fh:
        records += 1
        for k, pat in leak_checks.items():
            leaks[k] += len(pat.findall(line))
        if username and len(username) >= 3:
            username_anywhere += line.lower().count(username.lower())
        rec = json.loads(line)
        msgs = rec["messages"]
        meta = rec["metadata"]
        users = [m for m in msgs if m["role"] == "user"]
        assts = [m for m in msgs if m["role"] == "assistant"]
        if not users: schema_issues["missing_user"] += 1
        if not assts: schema_issues["missing_asst"] += 1
        call_ids = {tc["id"] for m in assts for tc in (m.get("tool_calls") or [])}
        resp_ids = {m["tool_call_id"] for m in msgs if m["role"] == "tool"}
        schema_issues["unmatched_tool_calls"] += len(call_ids - resp_ids)
        schema_issues["orphan_tool_msgs"] += len(resp_ids - call_ids)
        last_u = ""
        for m in msgs:
            if m["role"] == "user":
                last_u = m.get("content") or ""
            elif m["role"] == "assistant":
                c = m.get("content") or ""
                r = m.get("reasoning_content") or ""
                model = m.get("model") or meta.get("model") or ""
                if meta["source"] != "antigravity" and not thai_prose_models.match(model) and thai_re.search(c):
                    schema_issues["thai_prose_from_other_models"] += 1
                if cjk_re.search(c + "\n" + r) and not cjk_re.search(last_u) and not m.get("context_only"):
                    schema_issues["cjk_leakage"] += 1

print(json.dumps({"records": records, "leaks": leaks, "username_anywhere": username_anywhere, "schema_issues": schema_issues}, indent=2))
assert all(v == 0 for v in leaks.values()), "PRIVACY LEAK DETECTED — DO NOT TRANSFER"
assert all(v == 0 for v in schema_issues.values()), "SCHEMA/POLICY VIOLATION — DO NOT TRANSFER"
```

**Do NOT transfer or package until both assertions pass with ALL values equal to `0`.**

---

## Step 5 — Exact Output Schema & Packaging

### 5.1 Normalized JSONL Record Format (one JSON object per line, UTF-8)

Must match `scripts/02_redact_normalize.py` exactly so records drop directly into `MinosFT/data/interim/`:

```json
{
  "messages": [
    {"role": "user", "content": "Inspect configs and fix the failing test."},
    {
      "role": "assistant",
      "content": "",
      "reasoning_content": "Let me read the config and test file in parallel first.",
      "tool_calls": [
        {
          "id": "call_1",
          "type": "function",
          "function": {
            "name": "read_file",
            "arguments": "{\"path\": \"<REPO>/project/config.yaml\"}"
          }
        },
        {
          "id": "call_2",
          "type": "function",
          "function": {
            "name": "read_file",
            "arguments": "{\"path\": \"<REPO>/project/tests/test_app.py\"}"
          }
        }
      ]
    },
    {"role": "tool", "tool_call_id": "call_1", "content": "...redacted output (<= 20000 chars)..."},
    {"role": "tool", "tool_call_id": "call_2", "content": "...redacted output (<= 20000 chars)..."},
    {
      "role": "assistant",
      "content": "Updated the threshold and verified tests pass.",
      "reasoning_content": ""
    }
  ],
  "metadata": {
    "source": "antigravity",
    "model": "gemini-4-neon-medium",
    "model_weight": 3.0,
    "has_recovery": false,
    "parallel_tool_calls": 1,
    "has_thai_prose": false,
    "thinking_tier": "routine"
  }
}
```

Field notes:
- `function.arguments` **must** be a JSON-encoded string (not a nested dict).
- Omit `tool_calls` on assistant messages that make no tool calls.
- `context_only: true` on an assistant message with CJK leakage: it is shown, never taught (#74). Omit it otherwise.
- `model` on an assistant message that another model than `metadata.model` wrote (#74). Omit it otherwise.
- `metadata.model_weight` = `source_rebalance_weight * model_tier_weight` (e.g., `gemini-4-neon-medium` = `2.0 * 1.5 = 3.0`; `gemini-helium-high` = `2.0 * 1.0 = 2.0`; `gemini-4-hydrogen-*` = `2.0 * 0.6 = 1.2`; `claude-fable-*` and `claude-opus-5-6*` = `1.5 * 2.0 = 3.0`; other `claude-opus-*` = `1.5`).
- `metadata.parallel_tool_calls` = integer count of assistant turns in the record with `len(tool_calls) >= 2`.
- `metadata.thinking_tier` = dominant/max tier across assistant turns in the record: `"trivial"` (`< 50` chars), `"routine"` (`50–600` chars), or `"deep"` (`> 600` chars).

### 5.2 Manifest Format (`remote_<machine_label>_manifest.json`)

Emit the exact keys produced by `scripts/02_redact_normalize.py`:

```json
{
  "generated_at_utc": "2026-12-22T12:00:00Z",
  "filter_rules_sha256": "<sha256 of configs/filter_rules.yaml if available, else rule-version string>",
  "limit_per_source": null,
  "files_scanned": {"antigravity": 0, "claude": 0, "codex": 0, "opencode": 0},
  "records_emitted": {"antigravity": 0, "claude": 0, "codex": 0, "opencode": 0},
  "turns_kept": {"antigravity": 0, "claude": 0, "codex": 0, "opencode": 0},
  "turns_excluded_model": {"antigravity": 0, "claude": 0, "codex": 0, "opencode": 0},
  "claude_deduped_chunks": 0,
  "dropped_noise_records": 0,
  "dropped_base64_blocks": 0,
  "dropped_thai_prose": {"claude": 0, "codex": 0, "opencode": 0},
  "dropped_cjk_leakage": 0,
  "untaught_cjk_leakage": 0,
  "dropped_redundant_loops": 0,
  "dropped_redundant_tool_calls": 0,
  "truncated_tool_results": 0,
  "redaction_hits": 0,
  "thinking_tiers": {"trivial": 0, "routine": 0, "deep": 0},
  "parse_errors": 0
}
```

### 5.3 Compress & Transfer Into MinosFT

1. Compress with `zstandard` (level 9–12 keeps files tiny and streaming-friendly):
   ```bash
   python -c "import zstandard as z, pathlib; p=pathlib.Path('remote_<label>_normalized.jsonl'); o=p.with_suffix('.jsonl.zst'); o.write_bytes(z.ZstdCompressor(level=10).compress(p.read_bytes())); print(o, o.stat().st_size)"
   ```
   *(For large files > 500 MB, stream-compress instead of `read_bytes()`.)*
2. Generate SHA-256 checksums (`sha256sum` on macOS/Linux, `Get-FileHash -Algorithm SHA256` on PowerShell).
3. If `.dsh/sessions` yielded Stage 2 rejected traces, save them **separately** as `remote_<label>_rejected.jsonl.zst` (run the **same** privacy redaction & leak check on `rejected.jsonl` before compressing — CJK leakage is expected in `rejected.jsonl`, secrets/paths/usernames are NOT).
4. Place received files on the main MinosFT machine under:
   - `data/interim/remote_<label>_normalized.jsonl.zst`
   - `data/interim/remote_<label>_manifest.json`
   - `data/interim/remote_<label>_rejected.jsonl.zst` *(optional)*
5. Clean the export again with this repo's redactor, then remove the original `.zst` from `data/interim/` so only the cleaned file is used:
   ```bash
   python scripts/02_redact_normalize.py --sanitize data/interim/remote_<label>_normalized.jsonl.zst --out data/interim/remote_<label>_normalized.jsonl
   ```
   *(Remember: `data/` is strictly gitignored — never commit exported logs to Git.)*
