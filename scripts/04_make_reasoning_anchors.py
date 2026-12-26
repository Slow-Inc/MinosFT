#!/usr/bin/env python3
"""Let the served base model solve problems with computed answers, and keep what it got right (#13).

Not used since 2026-12-25: the anchors of the built set are answers by Opus 5.6, written outside this repository, and no
answer by the base model is trained on. Kept for the record of round 1.

These examples hold the model's own way of reasoning, so that training on teacher sessions does not wear it away
(docs/research/references.md, "Keep the model's own way of reasoning"). The problem families differ from the evaluation's.

    python scripts/04_make_reasoning_anchors.py --url http://127.0.0.1:8091/v1 --key-file KEY --out data/interim/anchors_normalized.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.harness_eval import CJK_RE, client  # noqa: E402
from eval.reasoning import ANCHOR, is_right, problems  # noqa: E402

MAX_THINKING_CHARS = 9000  # a longer chain on these problems is the circling that training should reduce


def keep(reply: dict, answer: str) -> bool:
    text = reply["reasoning_content"] + reply["content"]
    return (reply["finish_reason"] == "stop" and is_right(reply["content"], answer) and not CJK_RE.search(text)
            and 0 < len(reply["reasoning_content"]) <= MAX_THINKING_CHARS)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--key-file", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--per-family", type=int, default=40)
    args = ap.parse_args()
    chat = client(args.url.rstrip("/"), json.loads(args.key_file.read_text(encoding="utf-8"))["api_key"])
    done = args.out.with_suffix(".done")
    seen = set(done.read_text().split()) if done.exists() else set()
    kept = 0
    todo = problems(ANCHOR, args.per_family, seed=77)
    todo.sort(key=lambda p: int(p["id"].split("-")[1]))  # every family early, so a partial run is balanced
    for n, p in enumerate(todo):
        if p["id"] in seen:
            continue
        reply = chat([{"role": "user", "content": p["prompt"]}], None)
        good = keep(reply, p["answer"])
        kept += good
        if good:
            record = {"messages": [{"role": "user", "content": p["prompt"]},
                                   {"role": "assistant", "content": reply["content"], "reasoning_content": reply["reasoning_content"]}],
                      "metadata": {"source": "qwen4-self", "model": "Qwen4-35B-A3B", "model_weight": 1.0, "training_use": "full"}}
            with args.out.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        with done.open("a") as f:
            f.write(p["id"] + "\n")
        print(n, p["id"], "kept" if good else "dropped", reply["finish_reason"], len(reply["reasoning_content"]), "total", kept, flush=True)


if __name__ == "__main__":
    main()
