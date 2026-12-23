"""Merge a llama.cpp LoRA adapter into a copy of a GGUF, keeping each tensor's own type (#12).

Strata has no LoRA loader. Only the tensors named by the adapter are rewritten, in place, in the copy.

    python -m train.merge_lora_gguf BASE.gguf ADAPTER.gguf OUT.gguf
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from gguf import GGUFReader
from gguf.quants import dequantize, quantize


def stand_alone(reader: GGUFReader) -> None:
    """Strata takes the second shard (the engram) from --ple-gguf, and refuses a first shard that says it has a partner."""
    if count := reader.fields.get("split.count"):
        count.parts[count.data[0]][0] = 1


def merge(base: Path, adapter: Path, out: Path) -> dict[str, dict[str, float]]:
    """Write `out` and return, per merged tensor, the size of the change and the rounding error relative to it."""
    lora = GGUFReader(str(adapter))
    parts = {t.name: dequantize(t.data, t.tensor_type).astype(np.float32) for t in lora.tensors}
    names = sorted(n[: -len(".lora_a")] for n in parts if n.endswith(".lora_a"))
    if not names or len(parts) != 2 * len(names):
        raise ValueError(f"expected lora_a/lora_b pairs only, got {len(parts)} tensors for {len(names)} names")
    missing = set(names) - {t.name for t in GGUFReader(str(base)).tensors}
    if missing:
        raise ValueError(f"adapter tensors not in the base: {sorted(missing)}")
    alpha = float(lora.fields["adapter.lora.alpha"].contents())

    shutil.copyfile(base, out)
    copy = GGUFReader(str(out), "r+")
    stand_alone(copy)
    tensors = {t.name: t for t in copy.tensors}
    report = {}
    for name in names:
        a, b, t = parts[name + ".lora_a"], parts[name + ".lora_b"], tensors[name]
        old = dequantize(t.data, t.tensor_type)
        delta = (alpha / a.shape[0]) * (b @ a)
        t.data[...] = quantize(old + delta, t.tensor_type)
        applied = dequantize(t.data, t.tensor_type) - old
        size = float(np.linalg.norm(delta))
        report[name] = {
            "change_vs_weight": size / float(np.linalg.norm(old)),
            "rounding_vs_change": float(np.linalg.norm(applied - delta)) / size if size else 0.0,
        }
    return report


if __name__ == "__main__":
    print(json.dumps(merge(*map(Path, sys.argv[1:4])), indent=1))
