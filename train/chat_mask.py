"""Training labels for the assistant turns of a ChatML conversation (#12).

Unsloth's `train_on_responses_only` unmasks everything up to the next user turn. Qwen4 writes tool results as `tool`
turns, so that helper would also train the model to write tool output itself.
"""
from __future__ import annotations

IGNORE = -100


def assistant_labels(ids: list[int], header: list[int], end_id: int) -> list[int]:
    """Copy `ids` inside each assistant turn, end token included; IGNORE everywhere else."""
    labels = [IGNORE] * len(ids)
    n = len(header)
    i = 0
    while i < len(ids):
        if ids[i:i + n] != header:
            i += 1
            continue
        i += n
        while i < len(ids):
            labels[i] = ids[i]
            i += 1
            if ids[i - 1] == end_id:
                break
    return labels
