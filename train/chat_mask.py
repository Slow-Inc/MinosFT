"""Training labels for the assistant turns of a ChatML conversation (#12).

Unsloth's `train_on_responses_only` unmasks everything up to the next user turn. Qwen4 writes tool results as `tool`
turns, so that helper would also train the model to write tool output itself.
"""
from __future__ import annotations

IGNORE = -100


def assistant_labels(ids: list[int], header: list[int], end_id: int, trained: list[bool] | None = None) -> list[int]:
    """Copy `ids` inside each assistant turn, end token included; IGNORE everywhere else.

    `trained` says for each assistant turn whether it gets labels. It must cover exactly the turns found.
    """
    labels = [IGNORE] * len(ids)
    n = len(header)
    i = turn = 0
    while i < len(ids):
        if ids[i:i + n] != header:
            i += 1
            continue
        i += n
        turn += 1
        while i < len(ids):
            if trained is None or (turn <= len(trained) and trained[turn - 1]):
                labels[i] = ids[i]
            i += 1
            if ids[i - 1] == end_id:
                break
    if trained is not None and turn != len(trained):
        raise ValueError(f"{turn} assistant turns in the text, {len(trained)} flags")
    return labels


def epochs_that_fit(minutes: float, seconds_per_token: float, tokens: int, most: float) -> float:
    """How many epochs fit in the time, so that the learning rate schedule reaches its end before the deadline."""
    return min(most, round(60 * minutes / (seconds_per_token * tokens), 2))


def encode(example: dict, tok) -> dict[str, list[int]]:
    """Token ids and labels of one line written by scripts/03_filter_rebalance.py."""
    text = tok.apply_chat_template(example["messages"], tools=example["tools"] or None,
                                   reasoning_effort=example["reasoning_effort"], tokenize=False)
    ids = tok(text, add_special_tokens=False)["input_ids"]
    header = tok("<|im_start|>assistant\n", add_special_tokens=False)["input_ids"]
    end = tok.convert_tokens_to_ids("<|im_end|>")
    return {"input_ids": ids, "labels": assistant_labels(ids, header, end, [m["train"] for m in example["messages"] if m["role"] == "assistant"])}
