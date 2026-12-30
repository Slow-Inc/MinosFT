"""Encode a whole dataset with the real tokenizer and check what would be trained, before a GPU is paid for (#12).

    python -m train.check_dataset TOKENIZER_DIR MAX_TOKENS FILE.jsonl ... [--images DIR]
                                                          [--forbid-empty-thinking]

TOKENIZER_DIR holds `tokenizer.json` and `chat_template.jinja` of the `tokenizer-compat/` folder in the model's repository:
the files that the training run loads (`chat_mask.load_tokenizer`).

A picture counts for the pads that the model's processor makes of it. With --images, each one must also be a file of the
recorded size in that folder: the trainer reads it there, and another size would be another number of pads (#100).
"""
from __future__ import annotations

import hashlib
import json
import statistics
import sys
from pathlib import Path

from train.chat_mask import IGNORE, encode, load_tokenizer, picture_faults
from scripts.v5_distill.gates import broken_url_fragments

HEAD = 384  # --shell-head of the training run


def empty_thinking_turns(example: dict) -> list[int]:
    """Assistant turn indices with an empty reasoning_content in a thinking-mode example.

    Qwen4's template renders a missing reasoning_content as `<think></think>`. A prior empty block in the
    context raises P(</think>) from 0.04% to 33-59% (vLLM #72149), so v5 datasets must carry none.
    `reasoning_effort == "off"` examples are intentionally thought-free and are not checked.
    """
    if example.get("reasoning_effort") == "off":
        return []
    return [i for i, m in enumerate(example.get("messages") or [])
            if m.get("role") == "assistant" and not (m.get("reasoning_content") or "").strip()]


def main() -> None:
    argv = sys.argv[1:]
    images = Path(argv.pop(argv.index("--images") + 1)) if "--images" in argv else None
    argv = [a for a in argv if a != "--images"]
    forbid_empty = "--forbid-empty-thinking" in argv
    argv = [a for a in argv if a != "--forbid-empty-thinking"]
    folder, limit = Path(argv[0]), int(argv[1])
    tok = load_tokenizer(folder)
    vision = {tok.convert_tokens_to_ids(t) for t in ("<|vision_start|>", "<|image_pad|>", "<|vision_end|>")}
    for path in map(Path, argv[2:]):
        lengths, trained, pictures, pads = [], [], 0, 0
        for n, line in enumerate(path.open(encoding="utf-8")):
            e = json.loads(line)
            broken = broken_url_fragments(json.dumps(e, ensure_ascii=False))
            assert not broken, (path.name, n, "broken URL fragment", broken[:5])
            if forbid_empty:
                empty = empty_thinking_turns(e)
                assert not empty, (path.name, n, "empty thinking in context", empty)
            row = encode(e, tok)
            if n == 0:
                print(path.name, "ids", hashlib.sha256(json.dumps(row["input_ids"]).encode()).hexdigest())
            if not pictures and any(m.get("images") for m in e["messages"]):  # --expect-picture-ids of the training run
                print(path.name, "picture ids", hashlib.sha256(json.dumps(row["input_ids"]).encode()).hexdigest())
            learned = [x for x in row["labels"] if x != IGNORE]
            for thinking in (True, False):  # the short labels of a run must still teach the name of every tool
                short = tok.decode([x for x in encode(e, tok, thinking=thinking, shell_head=HEAD)["labels"] if x != IGNORE])
                named = [f"<function={c['function']['name']}>" for m in e["messages"] if m.get("train") for c in m.get("tool_calls") or []]
                assert all(short.count(name) >= named.count(name) for name in named), (path.name, n, "a tool name is not taught")
            text = tok.decode(learned)
            opened, closed = (learned.count(tok.convert_tokens_to_ids(t)) for t in ("<think>", "</think>"))
            turns = text.split("<|im_end|>")[:-1]
            want = [m for m in e["messages"] if m.get("train")]
            assert len(row["input_ids"]) <= limit and learned, (path.name, n, len(row["input_ids"]))
            assert not any(i in vision and label != IGNORE for i, label in zip(row["input_ids"], row["labels"])), (path.name, n, "a picture token is taught")
            if images is not None:
                assert not picture_faults(e, images), (path.name, n, picture_faults(e, images))
            pictures += sum(len(m.get("images") or ()) for m in e["messages"])
            pads += sum(i in vision for i in row["input_ids"])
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
              "trained tokens", sum(trained), f"({sum(trained) / sum(lengths):.1%})", "pictures", pictures, "picture tokens", pads,
              "" if images is not None or not pictures else "(files not checked: no --images)")


if __name__ == "__main__":
    main()
