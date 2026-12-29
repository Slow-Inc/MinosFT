"""How often a model repeats itself inside one block of thinking (#109).

The measure is the one the issue's numbers were taken with: a sentence of 40 characters or more that comes again, word
for word, in the same block. It misses near-repeats, so it counts fewer loops than a reader would.
"""
from __future__ import annotations

import collections
import re

MIN_CHARS = 40
THINK_END = "</think>"
TURN_END = "<|im_end|>"


def sentence_repeats(text: str, min_chars: int = MIN_CHARS) -> dict[str, int]:
    """Sentences of `min_chars` or more in `text`, how many of them are distinct, and the count of the most frequent one."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(s.strip()) >= min_chars]
    counts = collections.Counter(sentences)
    return {"sentences": len(sentences), "distinct": len(counts), "top": max(counts.values(), default=0)}


def split_reply(text: str) -> tuple[str, str, bool]:
    """A generated turn that starts inside its thinking: (thinking, what follows it, whether the thinking was closed)."""
    text = text.split(TURN_END)[0]
    thinking, closed, rest = text.partition(THINK_END)
    return thinking.strip(), rest.strip(), bool(closed)
