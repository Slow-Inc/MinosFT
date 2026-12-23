"""Encode a whole dataset with the real tokenizer and check what would be trained, before a GPU is paid for (#12).

    python -m train.check_dataset TOKENIZER_DIR MAX_TOKENS FILE.jsonl ...
"""
from __future__ import annotations

import hashlib
import json
import statistics
import sys
from pathlib import Path

from transformers import PreTrainedTokenizerFast

from train.chat_mask import IGNORE, encode

HEAD = 384  # --label-head of the training run


def main() -> None:
    folder, limit = Path(sys.argv[1]), int(sys.argv[2])
    tok = PreTrainedTokenizerFast(tokenizer_file=str(folder / "tokenizer.json"),
                                  chat_template=(folder / "chat_template.jinja").read_text(encoding="utf-8"))
    for path in map(Path, sys.argv[3:]):
        lengths, trained = [], []
        for n, line in enumerate(path.open(encoding="utf-8")):
            e = json.loads(line)
            row = encode(e, tok)
            if n == 0:
                print(path.name, "ids", hashlib.sha256(json.dumps(row["input_ids"]).encode()).hexdigest())
            learned = [x for x in row["labels"] if x != IGNORE]
            for thinking in (True, False):  # the short labels of a run must still teach the name of every tool
                short = tok.decode([x for x in encode(e, tok, HEAD, thinking)["labels"] if x != IGNORE])
                named = [f"<function={c['function']['name']}>" for m in e["messages"] if m.get("train") for c in m.get("tool_calls") or []]
                assert all(short.count(name) >= named.count(name) for name in named), (path.name, n, "a tool name is not taught")
            text = tok.decode(learned)
            opened, closed = (learned.count(tok.convert_tokens_to_ids(t)) for t in ("<think>", "</think>"))
            turns = text.split("<|im_end|>")[:-1]
            want = [m for m in e["messages"] if m.get("train")]
            assert len(row["input_ids"]) <= limit and learned, (path.name, n, len(row["input_ids"]))
            assert opened == closed == len(want), (path.name, n, "extra thinking tags", opened, closed, len(want))
            assert len(turns) == len(want) and "<|im_start|>" not in text, (path.name, n)
            for got, m in zip(turns, want):
                thinking = (m.get("reasoning_content") or "").strip()
                assert got.startswith(f"<think>{thinking}</think>"), (path.name, n, got[:80])
                assert bool(thinking) == (e["reasoning_effort"] != "off"), (path.name, n)
                assert got.count("<function=") >= len(m.get("tool_calls") or []), (path.name, n)
            lengths.append(len(row["input_ids"]))
            trained.append(len(learned))
        print(path.name, "examples", len(lengths), "tokens", sum(lengths), "median", statistics.median(lengths),
              "trained tokens", sum(trained), f"({sum(trained) / sum(lengths):.1%})")


if __name__ == "__main__":
    main()
