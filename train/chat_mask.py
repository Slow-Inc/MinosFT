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


def focus(labels: list[int], close_id: int, head: int | None = None, tail: int = 16, thinking: bool = True,
          call_id: int | None = None) -> list[int]:
    """Keep the labels that carry a decision.

    After the thinking, the text and each call (`call_id` opens one) are parts. A part longer than `head` + `tail` tokens is taught
    by its start (which tool, on what) and its end, not by the file it writes in between. With `thinking` off, the thinking stays in the text as context and gets no labels.
    """
    out, i = list(labels), 0
    while i < len(labels):
        if labels[i] == IGNORE:
            i += 1
            continue
        end = next((j for j in range(i, len(labels)) if labels[j] == IGNORE), len(labels))
        body = labels.index(close_id, i, end) + 1
        if not thinking:
            out[i:body] = [IGNORE] * (body - i)
        parts = [body, *(j for j in range(body + 1, end) if labels[j] == call_id), end]
        for start, stop in zip(parts, parts[1:]):
            if head is not None and stop - start > head + tail:
                out[start + head:stop - tail] = [IGNORE] * (stop - tail - start - head)
        i = end
    return out


def epochs_that_fit(minutes: float, seconds_per_token: float, tokens: int, most: float) -> float:
    """How many epochs fit in the time, so that the learning rate schedule reaches its end before the deadline."""
    return min(most, round(60 * minutes / (seconds_per_token * tokens), 2))


def encode(example: dict, tok, head: int | None = None, thinking: bool = True) -> dict[str, list[int]]:
    """Token ids and labels of one line written by scripts/03_filter_rebalance.py. `head`, `thinking`: see `focus`."""
    if any(m.get("images") for m in example["messages"]):
        # Rendered as text only, the turn after a picture would be taught to describe what it cannot see (#100)
        raise ValueError("this example holds images, and the trainer cannot show a picture yet (#100)")
    text = tok.apply_chat_template(example["messages"], tools=example["tools"] or None,
                                   reasoning_effort=example["reasoning_effort"], tokenize=False)
    ids = tok(text, add_special_tokens=False)["input_ids"]
    header = tok("<|im_start|>assistant\n", add_special_tokens=False)["input_ids"]
    end = tok.convert_tokens_to_ids("<|im_end|>")
    labels = assistant_labels(ids, header, end, [m["train"] for m in example["messages"] if m["role"] == "assistant"])
    return {"input_ids": ids, "labels": focus(labels, tok.convert_tokens_to_ids("</think>"), head, thinking=thinking,
                                              call_id=tok.convert_tokens_to_ids("<tool_call>"))}
