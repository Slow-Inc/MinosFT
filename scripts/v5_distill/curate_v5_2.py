"""Deterministic v5.2 curation funnel over a scripts/03_filter_rebalance.py --pool file.

Without annotations this emits the preview candidate pool. With ``--annotations``
(and ``--require-rubric`` for final selection) the annotation file drives one-pass
rubric v1.12 selection, adding behavior tags, primary behavior, keep/reject reasons,
evidence spans and review-only lanes to the manifest and selected examples.
Use ``--annotation-template PATH`` to export a blank JSONL worksheet for every
eligible candidate (post-deterministic-gates, including review-only-triage and
cap-dropped candidates). The funnel filters/tags; it does not fabricate or rewrite content.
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
from scripts.v5_distill.gates import broken_url_fragments
from scripts.v5_distill.rubric_v1_12 import (
    RUBRIC_VERSION,
    behavior_coverage,
    load_rubric_document,
    normalize_behavior_tags,
    route_violation,
    validate_primary_behavior,
)

ORCHESTRATION_TOOLS = {"Agent", "SendMessage", "Workflow", "ReadNotifications"}
SHELL_TOOLS = ("Bash", "bash", "exec_command", "shell_command", "run_command")
BEHAVIOR_SLICES = {"tool", "recovery", "planning", "reasoning"}
EXCLUDED_TRIAGE = {
    "exclude_workflow_or_subagent",
    "exclude_review_only_unless_micro_arc",
    "exclude_noise_or_AFK",
}
NON_REVIEW_EXCLUDED_TRIAGE = EXCLUDED_TRIAGE - {"exclude_review_only_unless_micro_arc"}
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


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_annotations(rows: list[dict[str, Any]] | None) -> dict[int, dict[str, Any]]:
    """Load one rubric annotation per pool_index; duplicate/malformed rows fail closed."""
    if rows is None:
        return {}
    if not isinstance(rows, list):
        raise ValueError("annotations must be a list of annotation objects")
    out: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("annotation row must be an object")
        if "pool_index" not in row:
            raise ValueError("annotation missing pool_index")
        raw_idx = row["pool_index"]
        if isinstance(raw_idx, bool) or not isinstance(raw_idx, int):
            raise ValueError(f"annotation pool_index must be an integer: {raw_idx!r}")
        idx = raw_idx
        if idx < 0:
            raise ValueError(f"annotation pool_index must be non-negative: {idx}")
        if idx in out:
            raise ValueError(f"duplicate annotation for pool_index {idx}")
        if not isinstance(row.get("keep"), bool):
            raise ValueError(f"annotation pool_index {idx} needs boolean keep")
        out[idx] = row
    return out


def _normalize_annotation(row: dict[str, Any]) -> dict[str, Any]:
    """Validate one annotation; semantic choices (keep/reject) and evidence are mandatory."""
    idx = row["pool_index"]
    if row["keep"] is False:
        reason = str(row.get("reject_reason") or "").strip()
        if not reason:
            raise ValueError(f"annotation pool_index {idx} rejected without reject_reason")
        raw_tags = row.get("behavior_tags")
        tags = normalize_behavior_tags(raw_tags) if raw_tags else []
        return {"keep": False, "reject_reason": reason, "pool_index": idx, "behavior_tags": tags}
    tags = normalize_behavior_tags(row.get("behavior_tags"))
    primary = validate_primary_behavior(row.get("primary_behavior"), tags)
    keep_reason = str(row.get("keep_reason") or "").strip()
    if not keep_reason:
        raise ValueError(f"annotation pool_index {idx} kept without keep_reason")
    spans = row.get("evidence_spans")
    if not isinstance(spans, list) or not spans or any(not isinstance(s, str) or not s.strip() for s in spans):
        raise ValueError(f"annotation pool_index {idx} kept without non-empty evidence_spans")
    review_only = row.get("review_only", False)
    if not isinstance(review_only, bool):
        raise ValueError(f"annotation pool_index {idx} review_only must be boolean")
    return {
        "keep": True,
        "pool_index": idx,
        "behavior_tags": tags,
        "primary_behavior": primary,
        "keep_reason": keep_reason,
        "evidence_spans": [s.strip() for s in spans],
        "review_only": review_only,
    }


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
        "malformed_url_selected": 0,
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
        if broken_url_fragments(_example_text(example)):
            counts["malformed_url_selected"] += 1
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
    annotations: list[dict[str, Any]] | None = None,
    require_rubric: bool = False,
    rubric_meta: dict[str, str] | None = None,
    provenance: dict[str, Any] | None = None,
    annotation_template_out: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Filter/tag a candidate pool deterministically; returns examples and a curation manifest."""
    if triage_rows is None or benchmark_lines is None:
        raise ValueError("curate_pool requires explicit triage_rows and benchmark_lines; audit inputs cannot be skipped")
    if rubric_meta is None:
        rubric_meta = load_rubric_document()
    if str(rubric_meta.get("version") or "") != RUBRIC_VERSION:
        raise ValueError(f"rubric metadata version mismatch: {rubric_meta.get('version')!r}")
    prov = dict(provenance or {})
    if "pool_sha256" not in prov:
        digest = hashlib.sha256()
        for example in pool:
            digest.update((json.dumps(example, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        prov["pool_sha256"] = digest.hexdigest()
    if annotations is not None and "annotations_sha256" not in prov:
        digest = hashlib.sha256()
        for row in annotations:
            digest.update((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        prov["annotations_sha256"] = digest.hexdigest()
    if "config_sha256" not in prov:
        prov["config_sha256"] = hashlib.sha256(
            json.dumps(rules, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
    prov.setdefault("input_sha256", None)
    prov.setdefault("annotations_sha256", None)
    annotations_by_idx = _load_annotations(annotations)
    annotated_mode = annotations is not None
    if require_rubric and not annotated_mode:
        raise ValueError("require_rubric=True requires an explicit annotations file")
    if require_rubric and not annotations_by_idx:
        raise ValueError("require_rubric=True requires at least one annotation")
    unknown_annotations = sorted(set(annotations_by_idx) - set(range(len(pool))))
    if unknown_annotations:
        raise ValueError(f"annotations refer to unknown pool_index values: {unknown_annotations[:10]}")
    # Validate every annotation's semantics before deterministic filters, so an
    # invalid annotation cannot hide behind a candidate that is gated out earlier.
    annotations_pre = {idx: _normalize_annotation(row) for idx, row in annotations_by_idx.items()}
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
    normalized_annotations: dict[int, dict[str, Any]] = {}
    rubric_rejections: list[dict[str, Any]] = []
    annotation_checked: set[int] = set()
    unannotated_eligible: list[int] = []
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
        review_only_candidate = disp == "exclude_review_only_unless_micro_arc"
        # Review-only triage is decided after deterministic gates: only a
        # candidate that survives those gates can enter a labelled micro-arc.
        if disp in NON_REVIEW_EXCLUDED_TRIAGE or (
            disp == "exclude_benchmark_eval_only" and not is_benchmark
        ):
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
        if annotation_template_out is not None:
            annotation_template_out.append({
                "pool_index": idx,
                "session": sid,
                "session_line": line,
                "tokens": tokens,
                "slice": slice_name,
                "content_tags": tags,
                "model": str(meta.get("model") or ""),
                "source": str(meta.get("source") or ""),
                "benchmark": is_benchmark,
                "review_only_triage": review_only_candidate,
                "keep": None,
                "behavior_tags": [],
                "primary_behavior": "",
                "keep_reason": "",
                "reject_reason": "",
                "evidence_spans": [],
                "review_only": review_only_candidate,
            })
        if review_only_candidate and not (annotated_mode and idx in annotations_pre):
            if annotated_mode and require_rubric:
                unannotated_eligible.append(idx)
            excluded[f"triage_{disp}"] += 1
            continue
        seen_messages.add(msg_key)
        if annotated_mode:
            ann = annotations_pre.get(idx)
            if ann is None:
                excluded["unannotated"] += 1
                unannotated_eligible.append(idx)
                continue
            annotation_checked.add(idx)
            if ann["keep"] is False:
                excluded["rubric_reject"] += 1
                rubric_rejections.append({
                    "pool_index": idx,
                    "session": sid,
                    "session_line": line,
                    "decision": "annotator_reject",
                    "reject_reason": ann["reject_reason"],
                    "behavior_tags": ann.get("behavior_tags", []),
                })
                continue
            if review_only_candidate and not ann["review_only"]:
                excluded["rubric_review_only_required"] += 1
                rubric_rejections.append({
                    "pool_index": idx,
                    "session": sid,
                    "session_line": line,
                    "decision": "review_only_required",
                    "reject_reason": "triage exclude_review_only_unless_micro_arc requires review_only:true",
                    "behavior_tags": ann["behavior_tags"],
                })
                continue
            route = route_violation(
                ann["behavior_tags"],
                source_kind="benchmark" if is_benchmark else "real_project",
                review_only=ann["review_only"],
            )
            if route:
                excluded["rubric_route_gate"] += 1
                rubric_rejections.append({
                    "pool_index": idx,
                    "session": sid,
                    "session_line": line,
                    "decision": "route_gate",
                    "behavior_tags": ann["behavior_tags"],
                    "reject_reason": f"route_violation: {route}",
                })
                continue
            normalized_annotations[idx] = ann
        groups[sid].append((idx, example, tags))

    if require_rubric and annotated_mode and unannotated_eligible:
        raise ValueError(
            "require_rubric=True requires annotations for every eligible candidate; "
            f"missing pool_index values: {unannotated_eligible[:10]}"
        )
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
    if require_rubric and annotated_mode and not selected:
        raise ValueError("require_rubric=True but no annotated candidates were selected")
    annotated_selected = [x for x in selected if x[0] in normalized_annotations]
    behavior_cov = (
        behavior_coverage([normalized_annotations[x[0]]["behavior_tags"] for x in annotated_selected])
        if annotated_mode
        else {"by_tag": {}, "by_parent": {}, "shortfalls": {}}
    )
    primary_behavior_counts = Counter(
        normalized_annotations[x[0]]["primary_behavior"] for x in annotated_selected
    )
    curated: list[dict[str, Any]] = []
    for received in selected:
        ex = annotate_example(received[1], benchmark=("benchmark" in received[4]))
        ann = normalized_annotations.get(received[0])
        if ann is not None:
            meta = dict(ex.get("metadata") or {})
            meta.update({
                "rubric_version": RUBRIC_VERSION,
                "behavior_tags": list(ann["behavior_tags"]),
                "primary_behavior": ann["primary_behavior"],
                "review_only": ann["review_only"],
                "keep_reason": ann["keep_reason"],
                "evidence_spans": list(ann["evidence_spans"]),
            })
            ex = {**ex, "metadata": meta}
        curated.append(ex)
    quota_tokens: Counter[str] = Counter()
    quota_examples: Counter[str] = Counter()
    for ex in curated:
        group = str((ex.get("metadata") or {}).get("primary_quota_group") or "")
        quota_tokens[group] += int((ex.get("metadata") or {}).get("tokens") or 0)
        quota_examples[group] += 1
    total_quota_tokens = sum(quota_tokens.values())
    quota_summary = {
        group: {
            "examples": quota_examples[group],
            "tokens": quota_tokens[group],
            "token_share": round(quota_tokens[group] / total_quota_tokens, 4) if total_quota_tokens else 0.0,
        }
        for group in sorted(quota_tokens)
    }
    gate_counts = selected_gate_counts(
        curated, input_lines=input_lines, benchmark_lines=benchmark, max_tokens=max_tokens,
    )
    if gate_counts["malformed_url_selected"]:
        raise ValueError(
            f"malformed URL fragments in {gate_counts['malformed_url_selected']} selected examples; "
            "repair 02 URL redaction/03 legacy placeholders before curation (#148)"
        )
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,
        "rubric_version": RUBRIC_VERSION,
        "inputs": {
            "pool_examples": len(pool),
            "input_sessions_mapped": len(input_lines),
            "triage_rows": len(triage),
            "benchmark_lines": len(benchmark),
            "exclude_benchmark": exclude_benchmark,
            "benchmark_detection": "audit_lines_or_prompt_path",
        },
        "rubric": {
            "document": rubric_meta,
            "mode": "annotated" if annotated_mode else "preview_unannotated",
            "enforced": bool(require_rubric),
            "annotations_supplied": len(annotations_by_idx),
            "annotations_checked": len(annotation_checked),
            "annotations_kept": len(normalized_annotations),
            "annotations_selected": len(annotated_selected),
            "annotations_rejected": len(rubric_rejections),
            "annotations_missing_from_selected": sum(
                1 for x in selected if x[0] not in normalized_annotations
            ),
            "annotations_ignored_by_deterministic_gates": len(
                set(annotations_by_idx) - annotation_checked
            ) if annotated_mode else 0,
        },
        "provenance": prov,
        "rubric_rejections": rubric_rejections,
        "quota_summary": quota_summary,
        "candidate_count": len(pool),
        "selected_count": len(curated),
        "excluded_counts": dict(excluded),
        "gates": {
            "max_tokens": max_tokens,
            "empty_thinking_selected": gate_counts["empty_thinking_selected"],
            "over_token_limit_selected": gate_counts["over_token_limit_selected"],
            "duplicate_messages_selected": gate_counts["duplicate_messages_selected"],
            "orchestration_selected": gate_counts["orchestration_selected"],
            "malformed_url_selected": gate_counts["malformed_url_selected"],
            "max_examples_per_session_default": default_cap,
            "mega_sessions_configured": len(mega),
            "mega_quota_max": max_selected,
            "mega_quota_ok": (len(selected) <= max_selected) if max_selected is not None else True,
            "mega_quota_trim_shortfall": quota_trim_shortfall,
            "mega_min_ok": not mega_min_shortfalls,
            "mega_min_shortfall_count": len(mega_min_shortfalls),
            "mega_target_sessions_absent": sorted(mega_targets_absent),
            "rubric_enforced": bool(require_rubric),
            "behavior_tags_missing_selected": sum(
                1 for ex in curated if not (ex.get("metadata") or {}).get("behavior_tags")
            ),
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
            "by_behavior_tag": behavior_cov["by_tag"],
            "by_parent_behavior": behavior_cov["by_parent"],
            "by_primary_behavior": dict(sorted(primary_behavior_counts.items())),
            "behavior_floor_shortfalls": behavior_cov["shortfalls"],
            "behavior_floors_applied": bool(annotated_mode),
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
                "behavior_tags": normalized_annotations.get(idx, {}).get("behavior_tags", []),
                "primary_behavior": normalized_annotations.get(idx, {}).get("primary_behavior"),
                "review_only": normalized_annotations.get(idx, {}).get("review_only", False),
                "keep_reason": normalized_annotations.get(idx, {}).get("keep_reason"),
                "evidence_spans": normalized_annotations.get(idx, {}).get("evidence_spans", []),
                "rubric_version": RUBRIC_VERSION if idx in normalized_annotations else None,
            }
            for (idx, _orig, sid, line, tags, _), ex in zip(selected, curated)
        ],
        "notes": (
            [
                "Annotation-driven rubric v1.12 selection; manifest/rubric records the frozen document hash, tag coverage/floors and keep/reject decisions.",
                "Manual audit sample and final build validation remain required before a final dataset.",
            ]
            if annotated_mode
            else [
                "This is a deterministic filtered/tagged candidate pool, not a completed final dataset.",
                "Provide --annotations (and --require-rubric for final selection) to record rubric v1.12 behavior tags/reasons.",
                "Stage 1/2 backfill for zero-think sessions and final quota/micro-arc curation remain compute-gated.",
            ]
        ),
        "template_eligible_count": len(annotation_template_out) if annotation_template_out is not None else None,
    }
    return curated, manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pool", type=Path, required=True)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--triage", type=Path, required=True)
    ap.add_argument("--benchmark-audit", type=Path, required=True)
    ap.add_argument("--annotations", type=Path, help="JSONL rubric v1.12 annotations keyed by pool_index")
    ap.add_argument("--rubric", type=Path, default=None,
                    help="audit report containing the frozen Rubric ID (default: docs/research/2026-12-30-coder-behavior-target-audit.md)")
    ap.add_argument("--require-rubric", action="store_true",
                    help="require annotation-driven selection with valid v1.12 tags/reasons/evidence")
    ap.add_argument("--annotation-template", type=Path,
                    help="write a blank JSONL worksheet for every eligible candidate (including review-only/capped candidates)")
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
    try:
        rubric_meta = load_rubric_document(args.rubric)
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
    try:
        annotations = _read_jsonl(args.annotations) if args.annotations else None
    except (OSError, ValueError) as exc:
        raise SystemExit(f"annotations not found: {args.annotations}: {exc}")
    provenance = {
        "pool_sha256": _file_sha256(args.pool),
        "input_sha256": _file_sha256(args.input),
        "config_sha256": _file_sha256(args.config),
        "annotations_sha256": _file_sha256(args.annotations) if args.annotations else None,
    }
    template_rows: list[dict[str, Any]] | None = [] if args.annotation_template else None
    try:
        curated, manifest = curate_pool(
            pool, input_lines=input_lines, rules=rules, triage_rows=triage,
            benchmark_lines=bench_lines, status=args.status, max_selected=args.max_selected,
            annotations=annotations, require_rubric=args.require_rubric, rubric_meta=rubric_meta,
            provenance=provenance, annotation_template_out=template_rows,
        )
    except ValueError as exc:
        raise SystemExit(str(exc))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "curated_v5_2.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in curated), encoding="utf-8", newline="\n",
    )
    (args.out_dir / "curation.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.annotation_template and template_rows is not None:
        args.annotation_template.parent.mkdir(parents=True, exist_ok=True)
        args.annotation_template.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in template_rows),
            encoding="utf-8", newline="\n",
        )
    print(json.dumps({"status": manifest["status"], "candidate_count": manifest["candidate_count"],
                      "selected_count": manifest["selected_count"], "excluded_counts": manifest["excluded_counts"],
                      "audit": manifest["audit"], "gates": manifest["gates"],
                      "template_eligible_count": manifest.get("template_eligible_count")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
