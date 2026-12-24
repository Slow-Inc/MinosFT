#!/usr/bin/env python3
"""Export Claude Thai thinking turns for Gemini Enterprise translation and ingest validated results (#27).

Validator rule: translate only, never expand — preserves Claude's terse, grounded thinking while removing
Thai script so 03_filter_rebalance._clean() no longer blanks ~72% of Claude's recorded thinking turns.
Results ingest into 03_filter_rebalance.py via --examples (#19), keyed by tool_call_id.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

THAI_RE = re.compile(r"[\u0E00-\u0E7F]")
CJK_EAST_ASIAN_RE = re.compile(r"[\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF]")
FLATTERY_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2705\u2728]|great question|certainly!|of course!|let me think carefully",
    re.IGNORECASE,
)


def max_translated_chars(source_thinking: str) -> int:
    """Upper bound enforcing 'translate only, never expand' (tight margin for Thai->English length)."""
    n = len(source_thinking.strip())
    return max(int(n * 1.45), n + 40)


def extract_translation_items(paths: Iterable[Path]) -> list[dict[str, Any]]:
    """Extract unique Claude assistant turns with Thai reasoning_content, keyed by first tool_call_id."""
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for path in paths:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                meta = rec.get("metadata") or {}
                if meta.get("source") != "claude":
                    continue
                model = meta.get("model", "")
                for msg in rec.get("messages") or []:
                    if not isinstance(msg, dict) or msg.get("role") != "assistant":
                        continue
                    rc = (msg.get("reasoning_content") or "").strip()
                    if not rc or not THAI_RE.search(rc):
                        continue
                    tcs = msg.get("tool_calls") or []
                    if not isinstance(tcs, list) or not tcs:
                        continue
                    cid = tcs[0].get("id")
                    if not cid or cid in seen_ids:
                        continue
                    seen_ids.add(cid)
                    tnames = [
                        (c.get("function") or {}).get("name", "")
                        for c in tcs
                        if isinstance(c, dict)
                    ]
                    items.append({
                        "tool_call_id": cid,
                        "model": model,
                        "tool_names": [n for n in tnames if n],
                        "source_thinking": rc,
                        "source_chars": len(rc),
                        "max_translated_chars": max_translated_chars(rc),
                    })
    return items


def validate_translation(source_thinking: str, translated_thinking: str) -> tuple[bool, str]:
    """Validate a single translated thinking block: translate only, never expand, 0 Thai/CJK/flattery."""
    tr = (translated_thinking or "").strip()
    if not tr:
        return False, "empty"
    if THAI_RE.search(tr):
        return False, "contains_thai"
    if CJK_EAST_ASIAN_RE.search(tr):
        return False, "contains_cjk"
    if FLATTERY_RE.search(tr):
        return False, "flattery"
    if len(tr) > max_translated_chars(source_thinking):
        return False, "expanded"
    return True, "ok"


def apply_translations(
    pool: Iterable[dict[str, Any]],
    translations: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Apply validated translations to pool examples keyed by tool_call_id for --examples ingest."""
    rewritten: list[dict[str, Any]] = []
    stats = {"examples_rewritten": 0, "turns_filled": 0}
    for ex in pool:
        msgs = ex.get("messages") or []
        filled = 0
        new_msgs = []
        for m in msgs:
            if not isinstance(m, dict) or m.get("role") != "assistant":
                new_msgs.append(m)
                continue
            tcs = m.get("tool_calls") or []
            cid = tcs[0].get("id") if isinstance(tcs, list) and tcs and isinstance(tcs[0], dict) else None
            if cid and cid in translations:
                new_msgs.append({**m, "reasoning_content": translations[cid], "train": True})
                filled += 1
            else:
                new_msgs.append(dict(m))
        if filled == 0:
            continue
        # Under effort="high", assistant turns without recorded thinking must stay train=False
        for m in new_msgs:
            if m.get("role") == "assistant" and not (m.get("reasoning_content") or "").strip():
                m["train"] = False
        rewritten.append({**ex, "messages": new_msgs, "reasoning_effort": "high"})
        stats["examples_rewritten"] += 1
        stats["turns_filled"] += filled
    return rewritten, stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export", help="Export Claude Thai thinking batches for Gemini Enterprise translation")
    p_exp.add_argument("inputs", type=Path, nargs="+")
    p_exp.add_argument("--out-dir", type=Path, required=True)
    p_exp.add_argument("--batch-size", type=int, default=40)

    p_ing = sub.add_parser("ingest", help="Validate translations and emit --examples JSONL")
    p_ing.add_argument("--export-manifest", type=Path, required=True)
    p_ing.add_argument("--results", type=Path, nargs="+", required=True)
    p_ing.add_argument("--pool", type=Path, required=True)
    p_ing.add_argument("--out", type=Path, required=True)

    args = ap.parse_args()
    if args.cmd == "export":
        items = extract_translation_items(args.inputs)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        batches = []
        for idx in range(0, len(items), args.batch_size):
            batch = items[idx:idx + args.batch_size]
            bname = f"translate_batch_{idx // args.batch_size:03d}.json"
            (args.out_dir / bname).write_text(json.dumps(batch, ensure_ascii=False, indent=2), encoding="utf-8")
            batches.append({"file": bname, "items": len(batch)})
        manifest = {
            "total_items": len(items),
            "batch_size": args.batch_size,
            "batches": batches,
            "validator_rule": "translate_only_never_expand (max_chars = max(int(src*1.45), src+40), 0 Thai, 0 CJK/Hangul/Kana, 0 flattery)",
        }
        (args.out_dir / "export_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"total_items": len(items), "batches": len(batches), "out_dir": str(args.out_dir)}, indent=2))
        return 0

    # ingest
    exp_dir = args.export_manifest.parent
    exp_manifest = json.loads(args.export_manifest.read_text(encoding="utf-8"))
    source_by_id: dict[str, str] = {}
    for b in exp_manifest["batches"]:
        for item in json.loads((exp_dir / b["file"]).read_text(encoding="utf-8")):
            source_by_id[item["tool_call_id"]] = item["source_thinking"]

    accepted: dict[str, str] = {}
    rejected: dict[str, int] = {}
    for rpath in args.results:
        data = json.loads(rpath.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get("results", [])
        for row in rows:
            cid = row.get("tool_call_id")
            if cid not in source_by_id:
                rejected["unknown_id"] = rejected.get("unknown_id", 0) + 1
                continue
            ok, reason = validate_translation(source_by_id[cid], row.get("translated_thinking", ""))
            if ok:
                accepted[cid] = row["translated_thinking"].strip()
            else:
                rejected[reason] = rejected.get(reason, 0) + 1

    pool = [json.loads(line) for line in args.pool.open("r", encoding="utf-8") if line.strip()]
    rewritten, stats = apply_translations(pool, accepted)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rewritten), encoding="utf-8", newline="\n")
    print(json.dumps({"accepted": len(accepted), "rejected": rejected, **stats, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
