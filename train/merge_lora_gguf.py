"""Merge a llama.cpp LoRA adapter into a copy of a GGUF, keeping each tensor's own type (#12).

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
from gguf import GGUFReader
from gguf.quants import dequantize, quantize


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
    tensors = {t.name: t for t in GGUFReader(str(out), "r+").tensors}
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
