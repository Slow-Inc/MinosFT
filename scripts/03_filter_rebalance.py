#!/usr/bin/env python3
"""Turn normalized sessions into Qwen4 training examples (#13).

An example is a run of messages from a self-contained starting point: the start of a session, or a later user turn long
enough to stand alone. Windows never start in the middle of a task, because the model would then learn to act on tool
results it cannot see.

Each output line: {"messages", "tools", "reasoning_effort", "metadata"}. An assistant message carries `train`: false when
the log did not record its thinking, so that a gap in the log is not taught as a decision not to think.

    python scripts/03_filter_rebalance.py --tokenizer DIR data/interim/full_normalized.jsonl ...
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("redact_normalize", ROOT / "scripts" / "02_redact_normalize.py")
norm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(norm)
load_rules = norm.load_rules

CONTROL_RE = re.compile(r"<\|[a-z_]+\|>")
JSON_TYPES = {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", dict: "object"}
Count = Callable[..., int]


def _clean(m: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any] | None:
    """One message in the form the Qwen4 template takes; None when it cannot be used."""
    if CONTROL_RE.search(json.dumps(m, ensure_ascii=False)):
        return None  # it would be tokenized as a real turn boundary
    m = dict(m)
    if m["role"] == "tool":
        limit = rules["examples"]["max_tool_result_chars"]
        cut = {"truncation": {**rules["truncation"], "max_tool_result_chars": limit,
                              "head_chars": limit // 2, "tail_chars": limit // 4}}
        m["content"] = norm.truncate_tool_result(m["content"], cut)[0]
    if m.get("tool_calls"):
        calls = []
        for c in m["tool_calls"]:
            args = c["function"]["arguments"]
            try:
                args = json.loads(args) if isinstance(args, str) else args
            except json.JSONDecodeError:
                return None
            if not isinstance(args, dict):
                return None
            calls.append({**c, "function": {"name": c["function"]["name"], "arguments": args}})
        m["tool_calls"] = calls
    return m


def _tools(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Declare the tools an example calls. The logs hold no schemas, so names and types come from the calls themselves."""
    seen: dict[str, dict[str, Any]] = defaultdict(dict)
    for m in messages:
        for c in m.get("tool_calls") or []:
            for key, value in c["function"]["arguments"].items():
                seen[c["function"]["name"]].setdefault(key, {"type": JSON_TYPES.get(type(value), "string")})
            seen[c["function"]["name"]]
    return [{"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": p}}}
            for n, p in sorted(seen.items())]


def _is_error(m: dict[str, Any]) -> bool:
    return m["role"] == "tool" and bool(norm.ERROR_LINE_RE.search(m["content"]))


def _slice(messages: list[dict[str, Any]], use: str, rules: dict[str, Any]) -> str:
    if use == "language_only":
        return "language"
    assistants = [m for m in messages if m["role"] == "assistant"]
    thinking = [m.get("reasoning_content") or "" for m in assistants]
    if not any(m.get("tool_calls") for m in assistants):
        return "reasoning" if any(thinking) else "trivial"
    errors = [i for i, m in enumerate(messages) if _is_error(m)]
    if errors and any(m["role"] == "assistant" for m in messages[errors[0]:]):
        return "recovery"
    return "planning" if max(map(len, thinking)) > rules["examples"]["planning_min_chars"] else "tool"


def _breaks_policy(messages: list[dict[str, Any]], source: str, rules: dict[str, Any]) -> bool:
    prompt = ""
    for m in messages:
        if m["role"] == "user":
            prompt = m["content"]
        elif m["role"] == "assistant":
            text = m["content"]
            if norm.should_drop_thai_prose(source, text, rules):
                return True
            if norm.has_cjk_leakage(f"{m.get('reasoning_content') or ''}\n{text}", prompt, rules):
                return True
    return False


def build_examples(record: dict[str, Any], rules: dict[str, Any], count: Count) -> list[dict[str, Any]]:
    cfg, meta, source_msgs = rules["examples"], record["metadata"], record["messages"]
    session = hashlib.sha256(source_msgs[0]["content"].encode()).hexdigest()[:16]
    use = meta.get("training_use", "full")
    examples, i = [], 0
    while i < len(source_msgs):
        first = source_msgs[i]
        if first["role"] != "user" or (i and len(first["content"]) < cfg["min_anchor_chars"]):
            i += 1
            continue
        window, size, end = [], 0, i
        while end < len(source_msgs):
            m = _clean(source_msgs[end], rules)
            if m is None:
                break
            size += count([m])
            if size > cfg["max_tokens"]:
                break
            window.append(m)
            end += 1
        i = max(end, i + 1)

        while window:
            while window and window[-1]["role"] != "assistant":
                window.pop()
            effort = "high" if any(m.get("reasoning_content") for m in window) else "off"
            if not window or count(window, _tools(window), effort) <= cfg["max_tokens"]:
                break
            window.pop()
        if not window or _breaks_policy(window, meta["source"], rules):
            continue
        for m in window:
            if m["role"] == "assistant":
                m["train"] = effort == "off" or bool(m.get("reasoning_content"))
        tools = _tools(window)
        examples.append({
            "messages": window, "tools": tools, "reasoning_effort": effort,
            "metadata": {"source": meta["source"], "model": meta["model"], "session": session,
                         "weight": meta["model_weight"], "slice": _slice(window, use, rules),
                         "tokens": count(window, tools, effort)},
        })
    return examples


def assemble(pool: list[dict[str, Any]], rules: dict[str, Any]) -> tuple[list, list, dict[str, Any]]:
    """Weighted sampling without replacement up to each slice's token target, then a split by session."""
    cfg = rules["examples"]
    rng = random.Random(cfg["seed"])
    picked, slices = [], {}
    for name, share in cfg["slice_shares"].items():
        target = int(cfg["target_tokens"] * share)
        members = [e for e in pool if e["metadata"]["slice"] == name]
        members.sort(key=lambda e: rng.random() ** (1 / max(e["metadata"]["weight"], 1e-6)), reverse=True)
        tokens = n = 0
        for e in members:
            if tokens >= target:
                break
            picked.append(e)
            tokens += e["metadata"]["tokens"]
            n += 1
        slices[name] = {"examples": n, "tokens": tokens, "target_tokens": target, "short_by": max(0, target - tokens)}

    def held_out(e: dict[str, Any]) -> bool:
        digest = hashlib.sha256(f"{cfg['seed']}:{e['metadata']['session']}".encode()).hexdigest()
        return int(digest[:8], 16) / 2**32 < cfg["validation_share"]

    rng.shuffle(picked)
    train, val = [e for e in picked if not held_out(e)], [e for e in picked if held_out(e)]
    by_source = Counter()
    for e in picked:
        by_source[e["metadata"]["source"]] += e["metadata"]["tokens"]
    return train, val, {"slices": slices, "tokens_by_source": dict(by_source), "train": len(train), "validation": len(val)}


def qwen4_counter(folder: Path) -> Count:
    from transformers import PreTrainedTokenizerFast

    template = (folder / "chat_template.jinja").read_text(encoding="utf-8")
    tok = PreTrainedTokenizerFast(tokenizer_file=str(folder / "tokenizer.json"), chat_template=template)

    def count(messages: list[dict[str, Any]], tools: list | None = None, effort: str = "off") -> int:
        text = tok.apply_chat_template(messages, tools=tools or None, reasoning_effort=effort, tokenize=False)
        return len(tok.encode(text, add_special_tokens=False))

    return count


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", type=Path, nargs="+")
    ap.add_argument("--tokenizer", type=Path, required=True, help="folder with tokenizer.json and chat_template.jinja")
    ap.add_argument("--config", type=Path, default=norm.DEFAULT_CONFIG_PATH)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed")
    args = ap.parse_args()
    rules, count = load_rules(args.config), qwen4_counter(args.tokenizer)

    pool, seen = [], set()
    for path in args.inputs:
        with path.open(encoding="utf-8") as f:
            for line in f:
                for e in build_examples(json.loads(line), rules, count):
                    key = hashlib.sha256(json.dumps(e["messages"], sort_keys=True).encode()).digest()
                    if key not in seen:
                        seen.add(key)
                        pool.append(e)
    train, val, manifest = assemble(pool, rules)
    available = defaultdict(lambda: {"examples": 0, "tokens": 0})
    for e in pool:
        available[e["metadata"]["slice"]]["examples"] += 1
        available[e["metadata"]["slice"]]["tokens"] += e["metadata"]["tokens"]
    turns = [m["train"] for e in train for m in e["messages"] if m["role"] == "assistant"]
    manifest.update(available=available, trained_turns=sum(turns), untrained_turns=len(turns) - sum(turns),
                    effort=dict(Counter(e["reasoning_effort"] for e in train)),
                    rules_sha256=hashlib.sha256(args.config.read_bytes()).hexdigest())
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("val", val)):
        with (args.out / f"{name}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in rows)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
