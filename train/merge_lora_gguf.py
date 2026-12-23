"""Merge a llama.cpp LoRA adapter into a copy of a GGUF, keeping its Q8_0 type (#12).

Strata has no LoRA loader. Only the tensors named by the adapter are rewritten, in place, in the copy.

    python -m train.merge_lora_gguf BASE.gguf ADAPTER.gguf OUT.gguf
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from gguf import GGMLQuantizationType, GGUFReader
from gguf.quants import dequantize


def round_q8(x: np.ndarray, old: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Q8_0 bytes of `x`, each value rounded up or down at random, with the odds of its distance to the two steps.

    The old weights sit on the steps, so rounding to the nearest one drops a change of less than half a step: it kept 8 to 36%
    of the first trained adapter. Random rounding keeps the change on average, for noise about as large as Q8_0's own.
    `old` is the tensor's bytes before the change: a block keeps its step size while its largest value still fits.
    """
    blocks, before = x.reshape(-1, 32), old.reshape(-1, 34)
    step = before[:, :2].copy().view(np.float16).astype(np.float32)
    largest = np.abs(blocks).max(axis=1, keepdims=True)
    step = np.where(largest <= 127 * step, step, largest / 127).astype(np.float16)
    scaled = np.divide(blocks, step, out=np.zeros_like(blocks), where=step != 0)
    values = np.clip(np.floor(scaled + rng.random(blocks.shape, dtype=np.float32)), -127, 127).astype(np.int8)
    return np.concatenate([step.view(np.uint8), values.view(np.uint8)], axis=1).reshape(old.shape)


def merge(base: Path, adapter: Path, out: Path) -> dict[str, dict[str, float]]:
    """Write `out` and return, per merged tensor, the size of the change, how much of it is in the file, and the rounding noise.

    `noise_on_adapter_inputs` is the noise in the directions the adapter reads, relative to the change.
    """
    lora = GGUFReader(str(adapter))
    parts = {t.name: dequantize(t.data, t.tensor_type).astype(np.float32) for t in lora.tensors}
    names = sorted(n[: -len(".lora_a")] for n in parts if n.endswith(".lora_a"))
    if not names or len(parts) != 2 * len(names):
        raise ValueError(f"expected lora_a/lora_b pairs only, got {len(parts)} tensors for {len(names)} names")
    types = {t.name: t.tensor_type for t in GGUFReader(str(base)).tensors}
    missing = set(names) - set(types)
    if missing:
        raise ValueError(f"adapter tensors not in the base: {sorted(missing)}")
    other = {types[n].name for n in names} - {GGMLQuantizationType.Q8_0.name}
    if other:
        raise ValueError(f"only Q8_0 tensors can be merged, the base has {sorted(other)}")
    alpha = float(lora.fields["adapter.lora.alpha"].contents())

    shutil.copyfile(base, out)
    tensors = {t.name: t for t in GGUFReader(str(out), "r+").tensors}
    report, rng = {}, np.random.default_rng(0)
    for name in names:
        a, b, t = parts[name + ".lora_a"], parts[name + ".lora_b"], tensors[name]
        old = dequantize(t.data, t.tensor_type)
        delta = (alpha / a.shape[0]) * (b @ a)
        t.data[...] = round_q8(old + delta, t.data, rng)
        applied = dequantize(t.data, t.tensor_type) - old
        size = float(np.linalg.norm(delta))
        inputs = np.linalg.qr(a.T)[0]
        report[name] = {
            "change_vs_weight": size / float(np.linalg.norm(old)),
            "change_kept": float((applied * delta).sum()) / size**2 if size else 1.0,
            "rounding_vs_change": float(np.linalg.norm(applied - delta)) / size if size else 0.0,
            "noise_on_adapter_inputs": float(np.linalg.norm((applied - delta) @ inputs)) / size if size else 0.0,
        }
    return report


def partner_stub(second: Path, out: Path) -> None:
    """A stand-in for the unchanged second shard (21.8 GB) beside the merged one: its header, then a hole.

    Strata wants both shards in one folder. It reads the data of the real one through --ple-gguf and --native-dense-gguf.
    """
    start = min(t.data_offset for t in GGUFReader(str(second)).tensors)
    with second.open("rb") as src, out.open("wb") as dst:
        if os.name == "nt":  # without the flag Windows would write the zeros
            subprocess.run(["fsutil", "sparse", "setflag", str(out)], check=True, capture_output=True)
        dst.write(src.read(start))
        dst.seek(second.stat().st_size - 1)  # truncate() would write the zeros on Windows
        dst.write(b"\0")


if __name__ == "__main__":
    print(json.dumps(merge(*map(Path, sys.argv[1:4])), indent=1))
