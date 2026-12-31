"""Training labels for the assistant turns of a ChatML conversation (#12).

Unsloth's `train_on_responses_only` unmasks everything up to the next user turn. Qwen4 writes tool results as `tool`
turns, so that helper would also train the model to write tool output itself.
"""
from __future__ import annotations

import math
import random
from collections import Counter
from itertools import groupby, zip_longest

IGNORE = -100
PATCH = 32  # pixels of one picture token along each side: a vision patch of 16, merged 2 x 2
MIN_PIXELS, MAX_PIXELS = 65536, 16777216  # preprocessor_config.json of Qwen4-35B-A3B: shortest_edge, longest_edge


def picture_pads(width: int, height: int) -> int:
    """How many `<|image_pad|>` tokens a picture of this size becomes (#100).

    The rule of `smart_resize` in transformers' Qwen2VL image processor, which the model's processor uses: each side
    goes to the nearest multiple of 32, and a picture outside the pixel limits is scaled to fit them first.
    """
    h, w = round(height / PATCH) * PATCH, round(width / PATCH) * PATCH
    if h * w > MAX_PIXELS:
        beta = math.sqrt(height * width / MAX_PIXELS)
        h, w = max(PATCH, math.floor(height / beta / PATCH) * PATCH), max(PATCH, math.floor(width / beta / PATCH) * PATCH)
    elif h * w < MIN_PIXELS:
        beta = math.sqrt(MIN_PIXELS / (height * width))
        h, w = math.ceil(height * beta / PATCH) * PATCH, math.ceil(width * beta / PATCH) * PATCH
    return (h // PATCH) * (w // PATCH)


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
          call_id: int | None = None, shell_head: int | None = None, shell: list[bool] | None = None,
          thinking_only: bool = False) -> list[int]:
    """Keep the labels that carry a decision.

    After the thinking, the text and each call (`call_id` opens one) are parts. A part longer than `head` + `tail` tokens is taught
    by its start (which tool, on what) and its end, not by the file it writes in between. With `thinking` off, the thinking stays in the text as context and gets no labels.
    With `thinking_only` on, only the `<think>...</think>` span keeps labels (used to compute `val_loss_thinking` separately from `val_loss`).
    `shell_head` is that limit for the calls that `shell` flags, one flag for each call of the taught turns in their order:
    the script in a shell call is cut, the file of a Write or an Edit is taught whole (#100).
    """
    out, i, call = list(labels), 0, 0
    while i < len(labels):
        if labels[i] == IGNORE:
            i += 1
            continue
        end = next((j for j in range(i, len(labels)) if labels[j] == IGNORE), len(labels))
        body = labels.index(close_id, i, end) + 1
        if thinking_only:  # `<think></think>` alone is no thinking: an `off` turn gets no label (#110)
            keep = body if body - i > 2 else i
            out[keep:end] = [IGNORE] * (end - keep)
            i = end
            continue
        if not thinking:
            out[i:body] = [IGNORE] * (body - i)
        parts = [body, *(j for j in range(body + 1, end) if labels[j] == call_id), end]
        for start, stop in zip(parts, parts[1:]):
            limit = head
            if shell is not None and labels[start] == call_id:  # the first part is the answer, or a call when the turn says nothing
                limit = shell_head if call < len(shell) and shell[call] else head
                call += 1
            if limit is not None and stop - start > limit + tail:
                out[start + limit:stop - tail] = [IGNORE] * (stop - tail - start - limit)
        i = end
    if not thinking_only and shell is not None and call != len(shell):
        raise ValueError(f"{call} calls in the labels, {len(shell)} flags")
    return out


def segment_weights(labels: list[int], close_id: int, reason_weight: float = 1.0, act_weight: float = 1.0) -> list[float]:
    """Per-token SAD loss weights separating `[REASON]` (`<think>...</think>`) from `[ACT]` (answer + tool calls, arXiv:2505.13820).

    `IGNORE` tokens get weight `0.0`; tokens up to and including `close_id` (`</think>`) get `reason_weight`;
    all subsequent taught tokens in the turn get `act_weight`.
    """
    weights = [0.0] * len(labels)
    i = 0
    while i < len(labels):
        if labels[i] == IGNORE:
            i += 1
            continue
        end = next((j for j in range(i, len(labels)) if labels[j] == IGNORE), len(labels))
        try:
            body = labels.index(close_id, i, end) + 1
        except ValueError:
            body = i
        for j in range(i, body):
            weights[j] = float(reason_weight)
        for j in range(body, end):
            weights[j] = float(act_weight)
        i = end
    return weights


def epochs_that_fit(minutes: float, seconds_per_token: float, tokens: int, most: float) -> float:
    """How many epochs fit in the time, so that the learning rate schedule reaches its end before the deadline."""
    return min(most, round(60 * minutes / (seconds_per_token * tokens), 2))


def probe_seconds_per_token(step_ends: list[float], sample_tokens: list[int], accumulate: int) -> float:
    """Seconds a token over a probe's steps 3 onward, leaving out both compile steps (#106, #120).

    `step_ends[i]` is when training step i+1 ended; each step consumes `accumulate` consecutive examples.
    Two steps are compile and are not a speed measure; the probe must have at least three steps.
    """
    if len(step_ends) < 3:
        raise ValueError(f"a speed probe needs at least 3 steps, got {len(step_ends)}")
    used = sample_tokens[2 * accumulate: accumulate * len(step_ends)]
    if not used:
        raise ValueError("a speed probe has no examples after the two compile steps")
    return (step_ends[-1] - step_ends[1]) / sum(used)


def order_training_examples(
    data: list[dict],
    accumulate: int,
    *,
    seed: int = 3407,
    balance_lengths: bool = False,
) -> list[dict]:
    """Order training rows so Step 1 exercises the true worst-case VRAM peak and optionally balances step lengths (#120).

    Step 1 (`ordered[:accumulate]`) pulls up to two heaviest multimodal rows (longest picture row, then most-pictures
    long row) and fills the rest with the longest rows overall. In v4, Step 1 was text-only (47.8 GiB) while mid-run
    multimodal rows peaked at 76.0 GiB; exercising both in Step 1 guarantees the probe sees the true memory ceiling.
    With `balance_lengths=True`, remaining rows are partitioned into `accumulate` length strata, shuffled inside each
    stratum, and interleaved round-robin so every optimizer step gets a steady token budget instead of swinging 100x.
    """
    if not data:
        return []
    k = max(1, int(accumulate))
    picked: list[dict] = []
    picked_ids: set[int] = set()

    def _take(row: dict) -> None:
        if len(picked) < k and id(row) not in picked_ids:
            picked.append(row)
            picked_ids.add(id(row))

    with_pics = [r for r in data if r.get("pictures")]
    if with_pics:
        _take(max(with_pics, key=lambda r: (len(r["input_ids"]), len(r["pictures"]))))
        rem_pics = [r for r in with_pics if id(r) not in picked_ids]
        if rem_pics and k >= 2:
            _take(max(rem_pics, key=lambda r: (len(r["pictures"]), len(r["input_ids"]))))
    for r in sorted(data, key=lambda r: -len(r["input_ids"])):
        if len(picked) >= k:
            break
        _take(r)

    rest = [r for r in data if id(r) not in picked_ids]
    rng = random.Random(seed)
    if not balance_lengths or k <= 1 or len(rest) < k:
        rng.shuffle(rest)
        return picked + rest

    by_len = sorted(rest, key=lambda r: -len(r["input_ids"]))
    strata: list[list[dict]] = []
    for i in range(k):
        lo = i * len(by_len) // k
        hi = (i + 1) * len(by_len) // k
        bucket = by_len[lo:hi]
        rng.shuffle(bucket)
        strata.append(bucket)
    balanced = [row for group in zip_longest(*strata) for row in group if row is not None]
    return picked + balanced


def offload_layers(text: str) -> int | str:
    """`--offload-layers`: how many decoder layers unsloth keeps in host RAM and swaps onto the card, or "auto" for its own plan."""
    if text == "auto":
        return text
    if not text.isdecimal():
        raise ValueError(f"--offload-layers is a layer count or auto, not {text!r}")
    return int(text)


SHELL_TOOLS = ("Bash", "bash", "PowerShell", "pwsh", "exec_command", "shell_command", "run_command")


# The modules of the text model that take an adapter, and how many the model has of each: from `model.safetensors.index.json`
# of unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit, read 2026-12-26
ADAPTER_MODULES = {"q_proj": 10, "k_proj": 10, "v_proj": 10, "o_proj": 10, "in_proj_qkv": 30, "in_proj_z": 30, "out_proj": 30}


def adapters(trained: list[str]) -> tuple[dict[str, int], list[str]]:
    """From the names of the trained parameters: the modules of the text model that hold an adapter, by kind, and the names outside the text model."""
    inside = [n for n in trained if ".language_model." in n]
    kinds = Counter(next((k for k in ADAPTER_MODULES if f".{k}." in n), "other") for n in inside if ".lora_A." in n)
    return dict(kinds), [n for n in trained if ".language_model." not in n]


def picture_types(ids: list[int], pad: int, grids: list[list[int]]) -> list[int]:
    """`mm_token_type_ids` of an example: 1 on the pads of a picture and 0 on text, as the model's processor marks them (#100).

    `grids` is `image_grid_thw` of the model's image processor: frames, rows and columns of vision patches for each
    picture, and four patches are one pad. Pads in the ids that are not those of the grids raise: the picture features
    would not fit them.
    """
    runs = [len(list(run)) for is_pad, run in groupby(ids, lambda x: x == pad) if is_pad]
    made = [t * h * w // 4 for t, h, w in grids]
    if runs != made:
        raise ValueError(f"pads of each picture in the ids: {runs}; made by the image processor: {made}")
    return [int(x == pad) for x in ids]


def picture_faults(example: dict, folder) -> list[str]:
    """The pictures of an example that cannot be shown as recorded: no file in `folder`, or a file of another size."""
    from pathlib import Path

    from PIL import Image  # needed only where pictures are checked or shown

    faults = []
    for p in (p for m in example["messages"] for p in m.get("images") or ()):
        file = Path(folder) / p["path"]
        if not file.is_file():
            faults.append(f"{p['path']}: no file")
            continue
        with Image.open(file) as picture:
            if picture.size != (p["width"], p["height"]):
                faults.append(f"{p['path']}: {picture.width}x{picture.height} on disk, {p['width']}x{p['height']} recorded")
    return faults


def with_picture_blocks(m: dict) -> dict:
    """A message as the chat template takes it: the pictures that 03 left in `images` are blocks after its text (#100)."""
    if not m.get("images"):
        return m
    return {k: v for k, v in m.items() if k != "images"} | {
        "content": [{"type": "text", "text": m["content"]}, *({"type": "image"} for _ in m["images"])]}


def load_tokenizer(folder):
    """The tokenizer and chat template in `folder`: the `tokenizer-compat/` files of the model's repository.

    Those files split text as the model's own tokenizer does. A tokenizer converted from elsewhere split 3 of the 6,590
    Thai texts of a validation set otherwise, so the local check and the training run both load the files here.
    """
    from pathlib import Path

    from transformers import PreTrainedTokenizerFast  # not needed by the tests, which have their own tokenizer

    folder = Path(folder)
    return PreTrainedTokenizerFast(tokenizer_file=str(folder / "tokenizer.json"),
                                   chat_template=(folder / "chat_template.jinja").read_text(encoding="utf-8"))


def encode(example: dict, tok, head: int | None = None, thinking: bool = True, shell_head: int | None = None,
           thinking_only: bool = False, reason_weight: float = 1.0, act_weight: float = 1.0) -> dict[str, list]:
    """Token ids and labels of one line written by scripts/03_filter_rebalance.py. `head`, `thinking`, `shell_head`: see `focus`.

    The template writes one `<|image_pad|>` for a picture. It is replaced by the pads that the processor makes of a picture
    of that size (`picture_pads`), so that the ids are those of the training run and the length is the length it sees.
    When `reason_weight != act_weight`, also emits per-token `loss_weights` for SAD segment-weighted training.
    """
    text = tok.apply_chat_template([with_picture_blocks(m) for m in example["messages"]], tools=example["tools"] or None,
                                   reasoning_effort=example["reasoning_effort"], tokenize=False)
    ids = tok(text, add_special_tokens=False)["input_ids"]
    pads = [picture_pads(p["width"], p["height"]) for m in example["messages"] for p in m.get("images") or ()]
    if pads:
        pad = tok.convert_tokens_to_ids("<|image_pad|>")
        if ids.count(pad) != len(pads):
            raise ValueError(f"{ids.count(pad)} picture tokens in the text, {len(pads)} pictures")
        sizes = iter(pads)
        ids = [x for i in ids for x in ([pad] * next(sizes) if i == pad else [i])]
    header = tok("<|im_start|>assistant\n", add_special_tokens=False)["input_ids"]
    end = tok.convert_tokens_to_ids("<|im_end|>")
    close_id = tok.convert_tokens_to_ids("</think>")
    taught = [m for m in example["messages"] if m["role"] == "assistant" and m["train"]]
    labels = assistant_labels(ids, header, end, [m["train"] for m in example["messages"] if m["role"] == "assistant"])
    shell = None if shell_head is None else [c["function"]["name"] in SHELL_TOOLS for m in taught for c in m.get("tool_calls") or []]
    focused = focus(labels, close_id, head, thinking=thinking,
                    call_id=tok.convert_tokens_to_ids("<tool_call>"), shell_head=shell_head, shell=shell,
                    thinking_only=thinking_only)
    out: dict[str, list] = {"input_ids": ids, "labels": focused}
    if reason_weight != act_weight and not thinking_only:
        out["loss_weights"] = segment_weights(focused, close_id, reason_weight=reason_weight, act_weight=act_weight)
    return out
