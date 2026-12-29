"""Deterministic v5.2 curation funnel over a scripts/03_filter_rebalance.py --pool file.

The funnel filters and tags candidate windows; it does not fabricate or rewrite content.
Its manifest records every exclusion, tag count, per-session cap hit, and gate result so a
later Stage 1/2 + final split can be audited against the same input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.v5_distill.adaptive_tier import annotate_example
from scripts.v5_distill.extractor import compute_session_id, is_benchmark_messages

ORCHESTRATION_TOOLS = {"Agent", "SendMessage", "Workflow", "ReadNotifications"}
SHELL_TOOLS = ("Bash", "bash", "exec_command", "shell_command", "run_command")
BEHAVIOR_SLICES = {"tool", "recovery", "planning", "reasoning"}
EXCLUDED_TRIAGE = {
    "exclude_workflow_or_subagent",
    "exclude_review_only_unless_micro_arc",
    "exclude_noise_or_AFK",
}
TEST_RE = re.compile(
    r"\b(?:pytest|unittest|vitest|jest|ctest|cargo test|go test|npm (?:run )?test|pnpm (?:run )?test|"
    r"bun (?:run )?test|node --test|shellcheck|tsc|eslint|ruff|mypy|pyright|biome|prettier|msbuild|"
    r"dotnet (?:build|test)|gradle|mvn)\b",
    re.IGNORECASE,
)
MERGE_RE = re.compile(r"\bgit\s+(?:merge|rebase|cherry-pick)\b|<<<<<<<|>>>>>>>|merge conflict", re.IGNORECASE)
KERNEL_RE = re.compile(r"\.(?:cu|cuh)\b|\bnvcc\b|\bcuda\b|kernel\.cu", re.IGNORECASE)
UI_RE = re.compile(r"\.(?:css|scss|sass|less|tsx|jsx|vue|svelte|html)\b", re.IGNORECASE)
PERF_RE = re.compile(r"\b(?:benchmark|throughput|latency|tok/s|tokens/s|nsys|ncu|profile)\b", re.IGNORECASE)
ML_RE = re.compile(r"\b(?:lora|qlora|epoch|loss|checkpoint|trainer|training step|fine-?tune)\b", re.IGNORECASE)
REVIEW_RE = re.compile(r"\b(?:review|audit|scrutinize|security)\b", re.IGNORECASE)
HONEST_END_RE = re.compile(
    r"\b(?:not verified|unverified|not tested|caveat|limitation|did not|could not|failed)\b", re.IGNORECASE
)


def _read_json(path: Path | None) -> Any:
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:  # iterate on newline only; str.splitlines() also splits U+2028 inside JSON strings
            if line.strip():
                rows.append(json.loads(line))
    return rows


def load_input_line_map(input_jsonl: Path) -> dict[str, int]:
    """Session fingerprint -> 0-based line in the normalized guided input."""
    out: dict[str, int] = {}
    with input_jsonl.open(encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if line.strip():
                rec = json.loads(line)
                out[compute_session_id(rec.get("messages") or [])] = i
    return out


def _tool_names(example: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for m in example.get("messages") or []:
        for call in m.get("tool_calls") or []:
            fn = call.get("function") or {}
            if fn.get("name"):
                names.add(str(fn["name"]))
    return names


def _example_text(example: dict[str, Any]) -> str:
    chunks = []
    for m in example.get("messages") or []:
        chunks.append(str(m.get("content") or ""))
        chunks.append(str(m.get("reasoning_content") or ""))
        for call in m.get("tool_calls") or []:
            chunks.append(json.dumps(call.get("function", {}).get("arguments"), ensure_ascii=False))
    return "\n".join(chunks)


def tag_example(example: dict[str, Any], *, benchmark: bool = False) -> list[str]:
    names = _tool_names(example)
    text = _example_text(example)
    tags: set[str] = set()
    if any(m.get("images") for m in example.get("messages") or []) or "read_image" in names:
        tags.add("image")
    if TEST_RE.search(text):
        tags.add("test")
    if MERGE_RE.search(text):
        tags.add("merge")
    if KERNEL_RE.search(text):
        tags.add("kernel")
    if UI_RE.search(text) or "screenshot" in text.lower():
        tags.add("ui")
    if PERF_RE.search(text):
        tags.add("perf")
    if ML_RE.search(text):
        tags.add("ml_train")
    if REVIEW_RE.search(text):
        tags.add("review")
    if ORCHESTRATION_TOOLS & names or "[Workflow harness" in text:
        tags.add("orchestration")
    finals = [m for m in example.get("messages") or [] if m.get("role") == "assistant" and str(m.get("content") or "").strip()]
    if finals and HONEST_END_RE.search(str(finals[-1].get("content") or "")):
        tags.add("honest_end")
    if benchmark:
        tags.add("benchmark")
    return sorted(tags)


def _taught_chars(example: dict[str, Any], shell_limit: int | None = None) -> int:
    """Taught text of an example, matching scripts/03_filter_rebalance.py density accounting."""
    def size(call: dict[str, Any]) -> int:
        fn = call.get("function") or {}
        args = fn.get("arguments")
        chars = len(json.dumps(args, ensure_ascii=False))
        return min(chars, shell_limit) if shell_limit and str(fn.get("name") or "") in SHELL_TOOLS else chars

    return sum(
        len(m.get("reasoning_content") or "") + len(m.get("content") or "")
        + sum(len(str((c.get("function") or {}).get("name") or "")) + size(c) for c in (m.get("tool_calls") or []))
        for m in example.get("messages") or []
        if m.get("role") == "assistant" and m.get("train")
    )


def _rank_examples(items: list[tuple[int, dict[str, Any], list[str]]],
                   cfg: dict[str, Any]) -> list[tuple[int, dict[str, Any], list[str]]]:
    """Order one session's candidates like 03's session selector: opening first, then density, then pool order."""
    def rank(item: tuple[int, dict[str, Any], list[str]]) -> tuple[int, float, int]:
        idx, example, _tags = item
        meta = example.get("metadata") or {}
        tokens = max(int(meta.get("tokens") or 0), 1)
        density = _taught_chars(example, cfg.get("max_density_call_chars")) / tokens
        return 0 if meta.get("opening") else 1, -density, idx

    return sorted(items, key=rank)


def selected_gate_counts(
    selected_examples: list[dict[str, Any]],
    *,
    input_lines: dict[str, int],
    benchmark_lines: set[int],
    max_tokens: int,
) -> dict[str, int]:
    """Count hard-gate violations and the benchmark audit count in the actual selected output."""
    counts = {
        "benchmark_selected": 0,
        "empty_thinking_selected": 0,
        "over_token_limit_selected": 0,
        "duplicate_messages_selected": 0,
        "orchestration_selected": 0,
    }
    seen: set[str] = set()
    for example in selected_examples:
        meta = example.get("metadata") or {}
        sid = str(meta.get("session") or "")
        if (
            input_lines.get(sid) in benchmark_lines
            or str(meta.get("source_kind") or "").strip().lower() == "benchmark"
            or bool(meta.get("benchmark_pack"))
            or is_benchmark_messages(example.get("messages") or [])
        ):
            counts["benchmark_selected"] += 1
        if int(meta.get("tokens") or 0) > max_tokens:
            counts["over_token_limit_selected"] += 1
        if example.get("reasoning_effort") != "off" and any(
            m.get("role") == "assistant" and m.get("train") and not str(m.get("reasoning_content") or "").strip()
            for m in example.get("messages") or []
        ):
            counts["empty_thinking_selected"] += 1
        if "orchestration" in tag_example(example):
            counts["orchestration_selected"] += 1
        key = hashlib.sha256(json.dumps(example.get("messages") or [], sort_keys=True).encode()).hexdigest()
        if key in seen:
            counts["duplicate_messages_selected"] += 1
        seen.add(key)
    return counts


def curate_pool(
    pool: list[dict[str, Any]],
    *,
    input_lines: dict[str, int],
    rules: dict[str, Any],
    triage_rows: list[dict[str, Any]],
    benchmark_lines: set[int],
    status: str = "preview_filtered_pool",
    max_selected: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Filter/tag a candidate pool deterministically; returns examples and a curation manifest."""
    if triage_rows is None or benchmark_lines is None:
        raise ValueError("curate_pool requires explicit triage_rows and benchmark_lines; audit inputs cannot be skipped")
    cfg = rules.get("examples") or {}
    exclude_benchmark = bool(cfg.get("exclude_benchmark", False))
    max_tokens = int(cfg.get("max_tokens", 32768))
    default_cap = cfg.get("max_examples_per_session")
    mega = {str(k): int(v) for k, v in (cfg.get("mega_examples_per_session") or {}).items()}
    mins = {str(k): int(v) for k, v in (cfg.get("mega_min_examples") or {}).items()}
    triage = {int(r["line"]): r for r in (triage_rows or [])}
    benchmark = set(benchmark_lines or set())
    excluded: Counter[str] = Counter()
    groups: dict[str, list[tuple[int, dict[str, Any], list[str]]]] = defaultdict(list)
    seen_messages: set[str] = set()
    for idx, example in enumerate(pool):
        meta = example.get("metadata") or {}
        sid = str(meta.get("session") or "")
        line = input_lines.get(sid)
        if line is None:
            excluded["unknown_session"] += 1
            continue
        is_benchmark = (
            line in benchmark
            or str(meta.get("source_kind") or "").strip().lower() == "benchmark"
            or bool(meta.get("benchmark_pack"))
            or is_benchmark_messages(example.get("messages") or [])
        )
        if exclude_benchmark and is_benchmark:
            excluded["benchmark"] += 1
            continue
        tri = triage.get(line)
        disp = str((tri or {}).get("disposition") or "")
        # Older audits marked collection benchmark rows as eval-only; under the
        # 2026-12-29 policy they are training data, so that disposition only
        # excludes non-benchmark rows (or the whole row when exclude_benchmark=True).
        if disp in EXCLUDED_TRIAGE or (disp == "exclude_benchmark_eval_only" and not is_benchmark):
            excluded[f"triage_{disp}"] += 1
            continue
        model = str(meta.get("model") or "").strip().lower()
        slice_name = str(meta.get("slice") or "").strip().lower()
        if model and not model.startswith("claude") and slice_name in BEHAVIOR_SLICES:
            excluded["non_claude_behavior"] += 1
            continue
        tags = tag_example(example, benchmark=is_benchmark)
        if "orchestration" in tags:
            excluded["orchestration_tool"] += 1
            continue
        tokens = int(meta.get("tokens") or 0)
        if tokens > max_tokens:
            excluded["over_token_limit"] += 1
            continue
        if example.get("reasoning_effort") != "off":
            empty = any(
                m.get("role") == "assistant" and m.get("train") and not str(m.get("reasoning_content") or "").strip()
                for m in example.get("messages") or []
            )
            if empty:
                excluded["empty_thinking"] += 1
                continue
        msg_key = hashlib.sha256(json.dumps(example.get("messages") or [], sort_keys=True).encode()).hexdigest()
        if msg_key in seen_messages:
            excluded["duplicate_messages"] += 1
            continue
        seen_messages.add(msg_key)
        groups[sid].append((idx, example, tags))

    selected: list[tuple[int, dict[str, Any], str, int, list[str], int]] = []
    sessions_out: list[dict[str, Any]] = []
    capped_sessions = 0
    capped_examples = 0
    mega_cap_hits = 0
    for sid, items in groups.items():
        line = int(input_lines[sid])
        items = _rank_examples(items, cfg)
        cap = mega.get(sid, default_cap)
        cap_i = int(cap) if cap else None
        keep = items[:cap_i] if cap_i else items
        dropped = len(items) - len(keep)
        if dropped:
            capped_sessions += 1
            capped_examples += dropped
            excluded["over_session_limit"] += dropped
            if sid in mega:
                mega_cap_hits += dropped
        for idx, example, tags in keep:
            selected.append((idx, example, sid, line, tags, len(items)))
        sessions_out.append({
            "session": sid, "line": line, "pool_count": len(items), "selected_count": len(keep),
            "cap": cap_i,
            "benchmark": any("benchmark" in ts for _, _, ts in keep),
            "tags": sorted({t for _, _, ts in keep for t in ts}),
        })
    quota_trimmed = 0
    quota_trim_shortfall = 0
    quota_trim_sessions: Counter[str] = Counter()
    if max_selected is not None and len(selected) > max_selected:
        counts = Counter(x[2] for x in selected)
        while len(selected) > max_selected:
            candidates = [
                (counts[sid] - mins.get(sid, 0), sid)
                for sid in counts if counts[sid] > mins.get(sid, 0)
            ]
            if not candidates:
                break
            _, drop_sid = max(candidates, key=lambda kv: (kv[0], kv[1]))
            for pos in range(len(selected) - 1, -1, -1):
                if selected[pos][2] == drop_sid:
                    selected.pop(pos)
                    counts[drop_sid] -= 1
                    quota_trimmed += 1
                    quota_trim_sessions[drop_sid] += 1
                    break
        quota_trim_shortfall = max(0, len(selected) - max_selected)
        final_counts = Counter(x[2] for x in selected)
        for s in sessions_out:
            s["selected_count"] = final_counts.get(s["session"], 0)
        if quota_trimmed:
            excluded["quota_trim"] = quota_trimmed
    final_counts = Counter(x[2] for x in selected)
    mega_min_shortfalls: dict[str, dict[str, int]] = {}
    mega_targets_absent: list[str] = []
    for sid, minimum_raw in mins.items():
        minimum = int(minimum_raw)
        if sid not in groups:
            mega_targets_absent.append(sid)
            continue
        selected_count = final_counts.get(sid, 0)
        if selected_count < minimum:
            mega_min_shortfalls[sid] = {
                "minimum": minimum,
                "available": len(groups[sid]),
                "selected": selected_count,
                "shortfall": minimum - selected_count,
            }
    selected.sort(key=lambda x: (x[3], x[0]))
    curated = [annotate_example(x[1], benchmark=("benchmark" in x[4])) for x in selected]
    gate_counts = selected_gate_counts(
        curated, input_lines=input_lines, benchmark_lines=benchmark, max_tokens=max_tokens,
    )
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,
        "inputs": {
            "pool_examples": len(pool),
            "input_sessions_mapped": len(input_lines),
            "triage_rows": len(triage),
            "benchmark_lines": len(benchmark),
            "exclude_benchmark": exclude_benchmark,
            "benchmark_detection": "audit_lines_or_prompt_path",
        },
        "candidate_count": len(pool),
        "selected_count": len(curated),
        "excluded_counts": dict(excluded),
        "gates": {
            "max_tokens": max_tokens,
            "empty_thinking_selected": gate_counts["empty_thinking_selected"],
            "over_token_limit_selected": gate_counts["over_token_limit_selected"],
            "duplicate_messages_selected": gate_counts["duplicate_messages_selected"],
            "orchestration_selected": gate_counts["orchestration_selected"],
            "max_examples_per_session_default": default_cap,
            "mega_sessions_configured": len(mega),
            "mega_quota_max": max_selected,
            "mega_quota_ok": (len(selected) <= max_selected) if max_selected is not None else True,
            "mega_quota_trim_shortfall": quota_trim_shortfall,
            "mega_min_ok": not mega_min_shortfalls,
            "mega_min_shortfall_count": len(mega_min_shortfalls),
            "mega_target_sessions_absent": sorted(mega_targets_absent),
        },
        "audit": {
            "benchmark_selected": gate_counts["benchmark_selected"],
        },
        "coverage": {
            "by_tag": dict(Counter(t for x in selected for t in x[4]).most_common()),
            "by_slice": dict(Counter(str((x[1].get("metadata") or {}).get("slice") or "") for x in selected)),
            "by_session_line": {str(x[3]): sum(1 for y in selected if y[3] == x[3]) for x in selected},
            "by_source_kind": dict(Counter(str((x.get("metadata") or {}).get("source_kind") or "") for x in curated)),
            "by_task_family": dict(Counter(str((x.get("metadata") or {}).get("task_family") or "") for x in curated)),
            "by_primary_quota_group": dict(Counter(str((x.get("metadata") or {}).get("primary_quota_group") or "") for x in curated)),
            "by_task_tier": dict(Counter(str((x.get("metadata") or {}).get("task_tier") or "") for x in curated)),
            "by_effort": dict(Counter(str((x.get("metadata") or {}).get("effort") or "") for x in curated)),
        },
        "caps": {
            "sessions_capped": capped_sessions, "examples_dropped": capped_examples, "mega_cap_hits": mega_cap_hits,
            "quota_trimmed": quota_trimmed, "quota_trim_sessions": dict(quota_trim_sessions),
            "mega_min_shortfalls": mega_min_shortfalls,
        },
        "sessions": sorted(sessions_out, key=lambda x: x["line"]),
        "items": [
            {
                "pool_index": idx,
                "session": sid,
                "session_line": line,
                "tokens": int((ex.get("metadata") or {}).get("tokens") or 0),
                "slice": (ex.get("metadata") or {}).get("slice"),
                "content_tags": tags,
                "benchmark": (ex.get("metadata") or {}).get("source_kind") == "benchmark",
                "benchmark_pack": (ex.get("metadata") or {}).get("benchmark_pack"),
                "source_kind": (ex.get("metadata") or {}).get("source_kind"),
                "task_tier": (ex.get("metadata") or {}).get("task_tier"),
                "tier_phase": (ex.get("metadata") or {}).get("tier_phase"),
                "tier_transition": (ex.get("metadata") or {}).get("tier_transition"),
                "effort": (ex.get("metadata") or {}).get("effort"),
                "task_family": (ex.get("metadata") or {}).get("task_family"),
                "primary_quota_group": (ex.get("metadata") or {}).get("primary_quota_group"),
            }
            for (idx, _orig, sid, line, tags, _), ex in zip(selected, curated)
        ],
        "notes": [
            "This is a deterministic filtered/tagged candidate pool, not a completed final dataset.",
            "Stage 1/2 backfill for zero-think sessions and final quota/micro-arc curation remain compute-gated.",
        ],
    }
    return curated, manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pool", type=Path, required=True)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--triage", type=Path, required=True)
    ap.add_argument("--benchmark-audit", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--status", default="preview_filtered_pool")
    ap.add_argument("--max-selected", type=int, default=None, help="Trim selected examples to this quota, respecting mega_min_examples")
    args = ap.parse_args(argv)
    rules = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    pool = _read_jsonl(args.pool)
    input_lines = load_input_line_map(args.input)
    triage_obj = _read_json(args.triage)
    if triage_obj is None or not isinstance(triage_obj.get("rows"), list):
        raise SystemExit(f"triage audit not found or malformed: {args.triage}")
    triage = triage_obj["rows"]
    bench_obj = _read_json(args.benchmark_audit)
    bench_sessions = ((bench_obj or {}).get("v8_2") or {}).get("sessions")
    if bench_obj is None or not isinstance(bench_sessions, list):
        raise SystemExit(f"benchmark audit not found or malformed: {args.benchmark_audit}")
    bench_lines = {int(x["line"]) for x in bench_sessions}
    curated, manifest = curate_pool(
        pool, input_lines=input_lines, rules=rules, triage_rows=triage,
        benchmark_lines=bench_lines, status=args.status, max_selected=args.max_selected,
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "curated_v5_2.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in curated), encoding="utf-8", newline="\n",
    )
    (args.out_dir / "curation.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "candidate_count": manifest["candidate_count"],
                      "selected_count": manifest["selected_count"], "excluded_counts": manifest["excluded_counts"],
                      "audit": manifest["audit"], "gates": manifest["gates"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
