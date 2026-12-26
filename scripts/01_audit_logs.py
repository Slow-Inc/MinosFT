#!/usr/bin/env python3
"""Read-only multi-source streaming log auditor for MinosFT.

Audits the local agent session logs of the sources that configs/filter_rules.yaml enables. Four are known; codex and
opencode are `enabled: false` since 2026-12-25 (GPT is no longer a teacher):
  - antigravity (~/.gemini/antigravity/brain)
  - claude (~/.claude/projects)
  - codex (~/.codex/sessions)
  - opencode (~/.local/share/opencode/opencode.db)

Strictly read-only (SQLite opened with ?mode=ro). Never emits personal local paths
or raw log content into the generated markdown report.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import fnmatch
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterator

import yaml
import zstandard as zstd

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "configs" / "filter_rules.yaml"
DEFAULT_OUT_PATH = Path(__file__).resolve().parents[1] / "docs" / "audit_report.md"

DEFAULT_SELF_CHECK_PATTERNS = [
    r"\bwait\b",
    r"\bactually\b",
    r"\bhold on\b",
    r"\bdouble[- ]?check\b",
    r"\bre[- ]?check\b",
    r"\bcheck again\b",
    r"\bwait a (?:second|moment)\b",
]


def load_rules(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    with open(config_path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def is_model_allowed(source: str, model: str | None, rules: dict[str, Any]) -> bool:
    """Return True iff `model` passes global denylist and source allowlist."""
    if not model or not isinstance(model, str):
        return False
    m = model.strip().lower()
    if not m:
        return False

    for pat in rules.get("global_model_denylist", []):
        if fnmatch.fnmatch(m, str(pat).lower()):
            return False

    src_cfg = rules.get("sources", {}).get(source, {})
    if not src_cfg or src_cfg.get("enabled") is False:
        return False

    allowlist = src_cfg.get("model_allowlist") or src_cfg.get("allowed_models") or []
    if not allowlist:
        return False

    return any(fnmatch.fnmatch(m, str(pat).lower()) for pat in allowlist)


def analyze_thinking_quality(text: str | None, rules: dict[str, Any]) -> dict[str, Any]:
    """Detect repetitive self-check loops without penalizing long progressive plans."""
    if not text or not isinstance(text, str) or not text.strip():
        return {
            "char_count": 0,
            "self_check_hits": 0,
            "self_check_per_1k": 0.0,
            "unique_4gram_ratio": 1.0,
            "is_redundant_loop": False,
        }

    rq = rules.get("reasoning_quality", {})
    min_chars = int(rq.get("min_chars_for_loop_check", 300))
    max_markers = float(rq.get("max_self_check_markers_per_1k_chars", 2.5))
    min_ratio = float(rq.get("min_unique_4gram_ratio", 0.55))
    patterns = rq.get("self_check_patterns") or DEFAULT_SELF_CHECK_PATTERNS

    char_count = len(text)
    self_check_hits = 0
    for pat in patterns:
        self_check_hits += len(re.findall(pat, text, flags=re.IGNORECASE))

    self_check_per_1k = (self_check_hits * 1000.0) / max(char_count, 1)

    words = re.findall(r"\w+", text.lower())
    if len(words) >= 4:
        grams = [tuple(words[i : i + 4]) for i in range(len(words) - 3)]
        unique_4gram_ratio = len(set(grams)) / len(grams)
    else:
        unique_4gram_ratio = 1.0

    is_redundant_loop = (char_count >= min_chars) and (
        (self_check_hits > max_markers * max(char_count / 1000, 1)) or (unique_4gram_ratio < min_ratio)
    )

    return {
        "char_count": char_count,
        "self_check_hits": self_check_hits,
        "self_check_per_1k": round(self_check_per_1k, 4),
        "unique_4gram_ratio": round(unique_4gram_ratio, 4),
        "is_redundant_loop": is_redundant_loop,
    }


def count_redundant_tool_calls(calls: list[tuple[str, str]]) -> int:
    """Count consecutive identical (tool_name, args_str) calls without intervening calls."""
    redundant = 0
    prev: tuple[str, str] | None = None
    for name, args in calls:
        curr = (str(name), str(args))
        if prev is not None and curr == prev:
            redundant += 1
        prev = curr
    return redundant


def _new_stats() -> dict[str, Any]:
    return {
        "files_scanned": 0,
        "bytes_scanned": 0,
        "allowed_turns": 0,
        "excluded_turns": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "redundant_tool_calls": 0,
        "has_recovery": False,
        "recovery_sessions": 0,
        "thinking_with_text": 0,
        "thinking_empty": 0,
        "thinking_chars": 0,
        "redundant_loop_turns": 0,
        "tool_results_over_20k": 0,
        "base64_blocks": 0,
        "compact_markers": 0,
        "allowed_models": Counter(),
        "excluded_models": Counter(),
        "mcp_tools": Counter(),
        "parse_errors": 0,
    }


def _merge_stats(dst: dict[str, Any], src: dict[str, Any]) -> None:
    for key in (
        "files_scanned",
        "bytes_scanned",
        "allowed_turns",
        "excluded_turns",
        "tool_calls",
        "tool_errors",
        "redundant_tool_calls",
        "recovery_sessions",
        "thinking_with_text",
        "thinking_empty",
        "thinking_chars",
        "redundant_loop_turns",
        "tool_results_over_20k",
        "base64_blocks",
        "compact_markers",
        "parse_errors",
    ):
        dst[key] += src[key]
    if src.get("has_recovery"):
        dst["has_recovery"] = True
    dst["allowed_models"].update(src["allowed_models"])
    dst["excluded_models"].update(src["excluded_models"])
    dst["mcp_tools"].update(src["mcp_tools"])


def _iter_jsonl_lines(fp: Path) -> Iterator[str]:
    if fp.suffix == ".zst":
        dctx = zstd.ZstdDecompressor()
        with open(fp, "rb") as raw_fh:
            with dctx.stream_reader(raw_fh) as reader:
                text_stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
                for line in text_stream:
                    yield line
    else:
        with open(fp, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                yield line


def _serialize_args(args: Any) -> str:
    if isinstance(args, str):
        return args
    try:
        return json.dumps(args, sort_keys=True, ensure_ascii=False)
    except TypeError:
        return str(args)


def _content_char_len(content: Any) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        total = 0
        for item in content:
            if isinstance(item, str):
                total += len(item)
            elif isinstance(item, dict):
                total += len(str(item.get("text") or item.get("content") or ""))
        return total
    if content is None:
        return 0
    return len(str(content))


def _has_base64_image(block: dict[str, Any]) -> bool:
    if block.get("type") == "image":
        src = block.get("source")
        if isinstance(src, dict) and src.get("type") == "base64":
            return True
        return True
    content = block.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and _has_base64_image(item):
                return True
    elif isinstance(content, str) and "data:image/" in content and ";base64," in content:
        return True
    return False


def audit_claude_file(fp: Path, rules: dict[str, Any]) -> dict[str, Any]:
    """Stream-audit a single Claude Code JSONL log file."""
    stats = _new_stats()
    stats["files_scanned"] = 1
    stats["bytes_scanned"] = fp.stat().st_size if fp.exists() else 0

    max_tool_chars = int(rules.get("truncation", {}).get("max_tool_result_chars", 20000))
    session_calls: list[tuple[str, str]] = []
    saw_tool_error = False

    for line in _iter_jsonl_lines(fp):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            stats["parse_errors"] += 1
            continue

        rtype = str(rec.get("type") or "")
        subtype = str(rec.get("subtype") or "")
        if "compact" in rtype.lower() or "compact" in subtype.lower():
            stats["compact_markers"] += 1

        if rtype == "assistant":
            msg = rec.get("message")
            if not isinstance(msg, dict):
                continue
            model = msg.get("model") or rec.get("model")
            if not is_model_allowed("claude", model, rules):
                stats["excluded_turns"] += 1
                stats["excluded_models"][str(model or "unknown")] += 1
                continue

            stats["allowed_turns"] += 1
            stats["allowed_models"][str(model)] += 1
            if saw_tool_error:
                stats["has_recovery"] = True

            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "thinking":
                        t = block.get("thinking") or ""
                        if isinstance(t, str) and t.strip():
                            stats["thinking_with_text"] += 1
                            stats["thinking_chars"] += len(t)
                            q = analyze_thinking_quality(t, rules)
                            if q["is_redundant_loop"]:
                                stats["redundant_loop_turns"] += 1
                        else:
                            stats["thinking_empty"] += 1
                    elif btype == "tool_use":
                        name = str(block.get("name") or "")
                        stats["tool_calls"] += 1
                        if name.startswith("mcp__"):
                            stats["mcp_tools"][name] += 1
                        session_calls.append((name, _serialize_args(block.get("input", {}))))
                    elif _has_base64_image(block):
                        stats["base64_blocks"] += 1

        elif rtype == "user":
            msg = rec.get("message")
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if _has_base64_image(block):
                        stats["base64_blocks"] += 1
                    if block.get("type") == "tool_result":
                        if block.get("is_error") is True:
                            stats["tool_errors"] += 1
                            saw_tool_error = True
                        if _content_char_len(block.get("content")) > max_tool_chars:
                            stats["tool_results_over_20k"] += 1

    stats["redundant_tool_calls"] = count_redundant_tool_calls(session_calls)
    if stats["has_recovery"]:
        stats["recovery_sessions"] = 1
    return stats


def audit_antigravity_file(fp: Path, rules: dict[str, Any]) -> dict[str, Any]:
    """Stream-audit a single Antigravity transcript JSONL file."""
    stats = _new_stats()
    stats["files_scanned"] = 1
    stats["bytes_scanned"] = fp.stat().st_size if fp.exists() else 0

    max_tool_chars = int(rules.get("truncation", {}).get("max_tool_result_chars", 20000))
    session_calls: list[tuple[str, str]] = []
    saw_tool_error = False

    for line in _iter_jsonl_lines(fp):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            stats["parse_errors"] += 1
            continue

        rtype = str(rec.get("type") or "")
        if rtype == "PLANNER_RESPONSE":
            model = rec.get("model")
            if not is_model_allowed("antigravity", model, rules):
                stats["excluded_turns"] += 1
                stats["excluded_models"][str(model or "unknown")] += 1
                continue

            stats["allowed_turns"] += 1
            stats["allowed_models"][str(model)] += 1
            if saw_tool_error:
                stats["has_recovery"] = True

            thinking = rec.get("thinking")
            if isinstance(thinking, str) and thinking.strip():
                stats["thinking_with_text"] += 1
                stats["thinking_chars"] += len(thinking)
                q = analyze_thinking_quality(thinking, rules)
                if q["is_redundant_loop"]:
                    stats["redundant_loop_turns"] += 1
            else:
                stats["thinking_empty"] += 1

            tool_calls = rec.get("tool_calls") or []
            if isinstance(tool_calls, list):
                for tc in tool_calls:
                    if not isinstance(tc, dict):
                        continue
                    name = str(tc.get("name") or "")
                    stats["tool_calls"] += 1
                    if name.startswith("mcp__"):
                        stats["mcp_tools"][name] += 1
                    args = tc.get("arguments", tc.get("args", {}))
                    session_calls.append((name, _serialize_args(args)))

        else:
            # Tool results or generic step outputs
            status = str(rec.get("status") or "").upper()
            if status in ("ERROR", "FAILED") or rec.get("is_error") is True:
                stats["tool_errors"] += 1
                saw_tool_error = True
            output = rec.get("output") or rec.get("result") or rec.get("content")
            if _content_char_len(output) > max_tool_chars:
                stats["tool_results_over_20k"] += 1
            if isinstance(output, str) and "data:image/" in output and ";base64," in output:
                stats["base64_blocks"] += 1

    stats["redundant_tool_calls"] = count_redundant_tool_calls(session_calls)
    if stats["has_recovery"]:
        stats["recovery_sessions"] = 1
    return stats


def _extract_codex_reasoning_text(payload: dict[str, Any]) -> str:
    summary = payload.get("summary")
    parts: list[str] = []
    if isinstance(summary, list):
        for item in summary:
            if isinstance(item, str) and item.strip():
                parts.append(item)
            elif isinstance(item, dict):
                txt = item.get("text") or item.get("summary_text") or ""
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt)
    elif isinstance(summary, str) and summary.strip():
        parts.append(summary)

    text = payload.get("text")
    if isinstance(text, str) and text.strip():
        parts.append(text)
    return "\n".join(parts).strip()


def audit_codex_file(fp: Path, rules: dict[str, Any]) -> dict[str, Any]:
    """Stream-audit a single Codex rollout file (.jsonl or .jsonl.zst)."""
    stats = _new_stats()
    stats["files_scanned"] = 1
    stats["bytes_scanned"] = fp.stat().st_size if fp.exists() else 0

    max_tool_chars = int(rules.get("truncation", {}).get("max_tool_result_chars", 20000))
    session_calls: list[tuple[str, str]] = []
    current_model: str | None = None
    current_turn_allowed = False
    saw_tool_error = False

    try:
        for line in _iter_jsonl_lines(fp):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                stats["parse_errors"] += 1
                continue

            rtype = str(rec.get("type") or "")
            payload = rec.get("payload")
            if not isinstance(payload, dict):
                continue

            if rtype == "turn_context":
                model = payload.get("model")
                if model is not None:
                    current_model = str(model)
                current_turn_allowed = is_model_allowed("codex", current_model, rules)
                if current_turn_allowed:
                    stats["allowed_turns"] += 1
                    stats["allowed_models"][str(current_model)] += 1
                    if saw_tool_error:
                        stats["has_recovery"] = True
                else:
                    stats["excluded_turns"] += 1
                    stats["excluded_models"][str(current_model or "unknown")] += 1

            elif rtype == "response_item":
                if not current_turn_allowed:
                    continue
                ptype = str(payload.get("type") or "")
                if ptype == "reasoning":
                    txt = _extract_codex_reasoning_text(payload)
                    if txt:
                        stats["thinking_with_text"] += 1
                        stats["thinking_chars"] += len(txt)
                        q = analyze_thinking_quality(txt, rules)
                        if q["is_redundant_loop"]:
                            stats["redundant_loop_turns"] += 1
                    else:
                        stats["thinking_empty"] += 1
                elif ptype in ("custom_tool_call", "function_call"):
                    name = str(payload.get("name") or "")
                    stats["tool_calls"] += 1
                    if name.startswith("mcp__"):
                        stats["mcp_tools"][name] += 1
                    raw_in = payload.get("input", payload.get("arguments", ""))
                    session_calls.append((name, _serialize_args(raw_in)))
                elif ptype in ("custom_tool_call_output", "function_call_output"):
                    out = payload.get("output") or ""
                    if _content_char_len(out) > max_tool_chars:
                        stats["tool_results_over_20k"] += 1
                    if isinstance(out, str) and (
                        "Exit code: 1" in out or '"exit_code": 1' in out or payload.get("is_error") is True
                    ):
                        stats["tool_errors"] += 1
                        saw_tool_error = True
    except zstd.ZstdError:
        stats["parse_errors"] += 1

    stats["redundant_tool_calls"] = count_redundant_tool_calls(session_calls)
    if stats["has_recovery"]:
        stats["recovery_sessions"] = 1
    return stats


def audit_opencode_db(db_path: Path, rules: dict[str, Any]) -> dict[str, Any]:
    """Read-only streaming audit of OpenCode SQLite database."""
    stats = _new_stats()
    db_path = Path(db_path)
    if not db_path.exists():
        return stats

    stats["files_scanned"] = 1
    stats["bytes_scanned"] = db_path.stat().st_size

    max_tool_chars = int(rules.get("truncation", {}).get("max_tool_result_chars", 20000))
    uri = f"file:{db_path.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        cur = con.cursor()
        allowed_msg_ids: set[str] = set()
        for msg_id, _session_id, raw_data in cur.execute("SELECT id, session_id, data FROM message"):
            if not raw_data:
                continue
            try:
                obj = json.loads(raw_data)
            except json.JSONDecodeError:
                stats["parse_errors"] += 1
                continue
            if obj.get("role") != "assistant":
                continue
            model = obj.get("modelID") or obj.get("model")
            if is_model_allowed("opencode", model, rules):
                stats["allowed_turns"] += 1
                stats["allowed_models"][str(model)] += 1
                allowed_msg_ids.add(str(msg_id))
            else:
                stats["excluded_turns"] += 1
                stats["excluded_models"][str(model or "unknown")] += 1

        session_calls: dict[str, list[tuple[str, str]]] = {}
        session_had_error: set[str] = set()
        session_recovered: set[str] = set()

        for msg_id, session_id, raw_data in cur.execute("SELECT message_id, session_id, data FROM part"):
            if str(msg_id) not in allowed_msg_ids or not raw_data:
                continue
            try:
                obj = json.loads(raw_data)
            except json.JSONDecodeError:
                stats["parse_errors"] += 1
                continue

            sid = str(session_id or "")
            ptype = str(obj.get("type") or "")
            if ptype == "compaction":
                stats["compact_markers"] += 1
            elif ptype == "reasoning":
                txt = obj.get("text") or ""
                if isinstance(txt, str) and txt.strip():
                    stats["thinking_with_text"] += 1
                    stats["thinking_chars"] += len(txt)
                    q = analyze_thinking_quality(txt, rules)
                    if q["is_redundant_loop"]:
                        stats["redundant_loop_turns"] += 1
                else:
                    stats["thinking_empty"] += 1
            elif ptype == "tool":
                name = str(obj.get("tool") or obj.get("name") or "")
                stats["tool_calls"] += 1
                if name.startswith("mcp__"):
                    stats["mcp_tools"][name] += 1
                state = obj.get("state") if isinstance(obj.get("state"), dict) else {}
                args_str = _serialize_args(state.get("input", obj.get("input", {})))
                session_calls.setdefault(sid, []).append((name, args_str))

                status = str(state.get("status") or "").lower()
                if status == "error" or state.get("error"):
                    stats["tool_errors"] += 1
                    session_had_error.add(sid)
                elif sid in session_had_error and status == "completed":
                    session_recovered.add(sid)

                out = state.get("output") or ""
                if _content_char_len(out) > max_tool_chars:
                    stats["tool_results_over_20k"] += 1

        for calls in session_calls.values():
            stats["redundant_tool_calls"] += count_redundant_tool_calls(calls)
        stats["recovery_sessions"] = len(session_recovered)
        stats["has_recovery"] = len(session_recovered) > 0
    finally:
        con.close()

    return stats


def _resolve_source_path(raw_path: str) -> Path:
    return Path(raw_path).expanduser()


def _collect_antigravity_files(root: Path) -> list[Path]:
    """Prefer transcript_full.jsonl over transcript.jsonl in each conversation directory."""
    if not root.exists():
        return []
    by_parent: dict[Path, list[Path]] = {}
    for fp in root.rglob("transcript*.jsonl"):
        if fp.name in ("transcript_full.jsonl", "transcript.jsonl"):
            by_parent.setdefault(fp.parent, []).append(fp)
    selected: list[Path] = []
    for files in by_parent.values():
        full = next((f for f in files if f.name == "transcript_full.jsonl"), None)
        selected.append(full if full is not None else files[0])
    return sorted(selected)


def audit_all_sources(rules: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Audit all enabled sources configured in filter_rules.yaml."""
    results: dict[str, dict[str, Any]] = {}
    sources_cfg = rules.get("sources", {})

    # 1. Antigravity
    ag_cfg = sources_cfg.get("antigravity", {})
    if ag_cfg.get("enabled", True):
        ag_stats = _new_stats()
        ag_root = _resolve_source_path(ag_cfg["path"])
        for fp in _collect_antigravity_files(ag_root):
            _merge_stats(ag_stats, audit_antigravity_file(fp, rules))
        results["antigravity"] = ag_stats

    # 2. Claude
    cl_cfg = sources_cfg.get("claude", {})
    if cl_cfg.get("enabled", True):
        cl_stats = _new_stats()
        cl_root = _resolve_source_path(cl_cfg["path"])
        if cl_root.exists():
            for fp in sorted(cl_root.rglob("*.jsonl")):
                _merge_stats(cl_stats, audit_claude_file(fp, rules))
        results["claude"] = cl_stats

    # 3. Codex
    cx_cfg = sources_cfg.get("codex", {})
    if cx_cfg.get("enabled", True):
        cx_stats = _new_stats()
        cx_root = _resolve_source_path(cx_cfg["path"])
        if cx_root.exists():
            files = sorted(list(cx_root.rglob("*.jsonl.zst")) + list(cx_root.rglob("*.jsonl")))
            for fp in files:
                _merge_stats(cx_stats, audit_codex_file(fp, rules))
        results["codex"] = cx_stats

    # 4. OpenCode
    oc_cfg = sources_cfg.get("opencode", {})
    if oc_cfg.get("enabled", True):
        oc_path = _resolve_source_path(oc_cfg["path"])
        results["opencode"] = audit_opencode_db(oc_path, rules)

    return results


def _fmt_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.2f}"


def _pct(num: int, denom: int) -> str:
    if denom <= 0:
        return "0.0%"
    return f"{(num * 100.0) / denom:.1f}%"


def render_audit_report(results: dict[str, dict[str, Any]], rules: dict[str, Any]) -> str:
    """Render privacy-safe markdown report with logical source names and aggregate metrics only."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    totals = _new_stats()
    for st in results.values():
        _merge_stats(totals, st)

    lines: list[str] = [
        "# Multi-Source Log Audit Report",
        "",
        f"> Generated: `{now}` by `scripts/01_audit_logs.py` (read-only streaming audit).",
        "> Privacy guarantee: logical source names and aggregate metrics only — no local filesystem paths, raw log lines, or secrets.",
        "",
        "## 1. Source Summary",
        "",
        "| Source | Weight | Files | Size (MB) | Allowed Turns | Excluded Turns | Tool Calls | Tool Errors | Recovery Sessions |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    sources_cfg = rules.get("sources", {})
    for src_name, st in results.items():
        weight = sources_cfg.get(src_name, {}).get("rebalance_weight", 1.0)
        lines.append(
            f"| `{src_name}` | {weight:.2f} | {st['files_scanned']:,} | {_fmt_mb(st['bytes_scanned'])} | "
            f"{st['allowed_turns']:,} | {st['excluded_turns']:,} | {st['tool_calls']:,} | "
            f"{st['tool_errors']:,} | {st['recovery_sessions']:,} |"
        )

    lines.append(
        f"| **Total** | — | **{totals['files_scanned']:,}** | **{_fmt_mb(totals['bytes_scanned'])}** | "
        f"**{totals['allowed_turns']:,}** | **{totals['excluded_turns']:,}** | **{totals['tool_calls']:,}** | "
        f"**{totals['tool_errors']:,}** | **{totals['recovery_sessions']:,}** |"
    )

    lines.extend(
        [
            "",
            "*Note: `gemini_cli` is intentionally disabled in `configs/filter_rules.yaml` (all 5,102 local files are `a2a-serv` metadata with 0 chat sessions).*",
            "",
            "## 2. Reasoning Quality & Bloat Metrics",
            "",
            "| Source | Thinking w/ Text | Thinking Empty | Avg Thinking Chars | Redundant Loop Turns | Redundant Tool Calls | `tool_result` > 20k | Base64 Blocks | Compact Markers |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )

    for src_name, st in results.items():
        avg_think = (
            f"{st['thinking_chars'] / st['thinking_with_text']:.0f}"
            if st["thinking_with_text"] > 0
            else "0"
        )
        loop_pct = _pct(st["redundant_loop_turns"], st["thinking_with_text"])
        lines.append(
            f"| `{src_name}` | {st['thinking_with_text']:,} | {st['thinking_empty']:,} | {avg_think} | "
            f"{st['redundant_loop_turns']:,} ({loop_pct}) | {st['redundant_tool_calls']:,} | "
            f"{st['tool_results_over_20k']:,} | {st['base64_blocks']:,} | {st['compact_markers']:,} |"
        )

    lines.extend(["", "## 3. Allowed vs. Excluded Model Breakdown", ""])
    for src_name, st in results.items():
        lines.append(f"### `{src_name}`")
        lines.append("")
        if st["allowed_models"]:
            top_allowed = ", ".join(f"`{m}` ({c:,})" for m, c in st["allowed_models"].most_common(10))
            lines.append(f"- **Allowed models:** {top_allowed}")
        else:
            lines.append("- **Allowed models:** none")
        if st["excluded_models"]:
            top_excluded = ", ".join(f"`{m}` ({c:,})" for m, c in st["excluded_models"].most_common(10))
            lines.append(f"- **Excluded models:** {top_excluded}")
        else:
            lines.append("- **Excluded models:** none")
        lines.append("")

    lines.extend(["## 4. Top MCP Tools Observed (`mcp__*`)", ""])
    if totals["mcp_tools"]:
        lines.append("| MCP Tool | Call Count |")
        lines.append("| :--- | ---: |")
        for tool_name, count in totals["mcp_tools"].most_common(20):
            lines.append(f"| `{tool_name}` | {count:,} |")
    else:
        lines.append("No `mcp__*` tool calls observed in allowed turns.")

    lines.extend(
        [
            "",
            "## 5. Filtering Policy Snapshot (`configs/filter_rules.yaml`)",
            "",
            f"- **Global model denylist:** {', '.join(f'`{p}`' for p in rules.get('global_model_denylist', []))}",
            f"- **Max thinking chars:** `{rules.get('reasoning_quality', {}).get('max_thinking_chars')}` (no flat cap — long progressive plans preserved)",
            f"- **Loop detection thresholds:** `max_self_check_markers_per_1k_chars={rules.get('reasoning_quality', {}).get('max_self_check_markers_per_1k_chars')}`, "
            f"`min_unique_4gram_ratio={rules.get('reasoning_quality', {}).get('min_unique_4gram_ratio')}`, "
            f"`min_chars_for_loop_check={rules.get('reasoning_quality', {}).get('min_chars_for_loop_check')}`",
            f"- **Tool result truncation cap:** `{rules.get('truncation', {}).get('max_tool_result_chars', 20000):,}` chars (head/tail + error lines)",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only multi-source log auditor for MinosFT.")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to filter_rules.yaml",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_PATH,
        help="Output path for generated audit_report.md",
    )
    args = parser.parse_args(argv)

    rules = load_rules(args.config)
    results = audit_all_sources(rules)
    report = render_audit_report(results, rules)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(f"Audit report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
