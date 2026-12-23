"""The merged GGUF must hold W + scale * B @ A, with every other byte unchanged (#12)."""
import ctypes
import os

import numpy as np
import pytest

gguf = pytest.importorskip("gguf")
from train.merge_lora_gguf import merge  # noqa: E402

Q8 = gguf.GGMLQuantizationType.Q8_0


def write(path, tensors, alpha=None, shards=None):
    w = gguf.GGUFWriter(str(path), "qwen3")
    if shards:
        w.add_uint16("split.count", shards)
    if alpha is not None:
        w.add_float32("adapter.lora.alpha", alpha)
    for name, data, qtype in tensors:
        w.add_tensor(name, data if qtype is None else gguf.quants.quantize(data, qtype), raw_dtype=qtype)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()


def disk_bytes(path):
    if os.name != "nt":
        return path.stat().st_blocks * 512
    high = ctypes.c_ulong(0)
    low = ctypes.WinDLL("kernel32").GetCompressedFileSizeW(str(path), ctypes.byref(high))
    return (high.value << 32) + (low & 0xFFFFFFFF)


def read(path):
    return {t.name: gguf.quants.dequantize(t.data, t.tensor_type) for t in gguf.GGUFReader(str(path)).tensors}


@pytest.fixture
def files(tmp_path):
    rng = np.random.default_rng(0)
    w = rng.normal(size=(8, 64)).astype(np.float32)
    a, b = rng.normal(size=(2, 64)).astype(np.float32), rng.normal(size=(8, 2)).astype(np.float32)
    write(tmp_path / "base.gguf", [("blk.0.attn_q.weight", w, Q8), ("blk.0.attn_k.weight", w, Q8)])
    write(tmp_path / "lora.gguf", [("blk.0.attn_q.weight.lora_a", a, None), ("blk.0.attn_q.weight.lora_b", b, None)], alpha=4.0)
    return tmp_path, w, a, b


def test_merged_tensor_is_base_plus_scaled_adapter(files):
    d, w, a, b = files
    merge(d / "base.gguf", d / "lora.gguf", d / "out.gguf")
    got = read(d / "out.gguf")["blk.0.attn_q.weight"]
    assert np.abs(got - (w + 2.0 * b @ a)).max() < 0.1  # alpha 4 / rank 2; Q8_0 rounding only


def test_untouched_tensor_and_base_file_are_unchanged(files):
    d, *_ = files
    before = (d / "base.gguf").read_bytes()
    merge(d / "base.gguf", d / "lora.gguf", d / "out.gguf")
    assert (d / "base.gguf").read_bytes() == before
    assert np.array_equal(read(d / "out.gguf")["blk.0.attn_k.weight"], read(d / "base.gguf")["blk.0.attn_k.weight"])


def test_a_change_smaller_than_the_rounding_step_survives(tmp_path):
    rng = np.random.default_rng(1)
    w = rng.normal(size=(256, 512)).astype(np.float32)
    a, b = rng.normal(size=(2, 512)).astype(np.float32), 0.002 * rng.normal(size=(256, 2)).astype(np.float32)
    write(tmp_path / "base.gguf", [("blk.0.attn_q.weight", w, Q8)])
    write(tmp_path / "lora.gguf", [("blk.0.attn_q.weight.lora_a", a, None), ("blk.0.attn_q.weight.lora_b", b, None)], alpha=2.0)
    old, change = read(tmp_path / "base.gguf")["blk.0.attn_q.weight"], b @ a
    report = merge(tmp_path / "base.gguf", tmp_path / "lora.gguf", tmp_path / "out.gguf")["blk.0.attn_q.weight"]
    applied = read(tmp_path / "out.gguf")["blk.0.attn_q.weight"] - old
    kept = float((applied * change).sum() / (change * change).sum())  # 1 is the whole change, 0 is none of it
    assert kept == pytest.approx(1, abs=0.05)
    assert report["change_kept"] == pytest.approx(kept, abs=1e-3)


def test_a_weight_type_without_this_rounding_is_refused(files):
    d, w, a, b = files
    write(d / "q4.gguf", [("blk.0.attn_q.weight", w, gguf.GGMLQuantizationType.Q4_0)])
    with pytest.raises(ValueError, match="Q4_0"):
        merge(d / "q4.gguf", d / "lora.gguf", d / "out.gguf")
    assert not (d / "out.gguf").exists()


def test_adapter_tensor_missing_from_the_base_is_refused(files):
    d, _, a, b = files
    write(d / "bad.gguf", [("blk.9.attn_q.weight.lora_a", a, None), ("blk.9.attn_q.weight.lora_b", b, None)], alpha=4.0)
    with pytest.raises(ValueError, match="blk.9.attn_q.weight"):
        merge(d / "base.gguf", d / "bad.gguf", d / "out.gguf")
    assert not (d / "out.gguf").exists()


def test_the_partner_stub_has_the_header_and_size_but_takes_no_space(files):
    from train.merge_lora_gguf import partner_stub
    d, *_ = files
    write(d / "second.gguf", [("engram", np.ones((64, 1 << 16), np.float32), None)], shards=2)
    partner_stub(d / "second.gguf", d / "stub.gguf")
    real, stub = (gguf.GGUFReader(str(d / n)) for n in ("second.gguf", "stub.gguf"))
    assert [(t.name, t.data_offset, t.n_bytes) for t in real.tensors] == [(t.name, t.data_offset, t.n_bytes) for t in stub.tensors]
    assert stub.fields["split.count"].contents() == 2 and not stub.tensors[0].data.any()
    assert (d / "stub.gguf").stat().st_size == (d / "second.gguf").stat().st_size
    assert disk_bytes(d / "stub.gguf") < (d / "second.gguf").stat().st_size / 10
