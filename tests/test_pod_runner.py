"""Offline tests for the Colab-rules-compliant RunPod staged runner and periodic backup puller (#120)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / "train" / "run_pod_staged.sh"


def _usable_bash() -> str | None:
    for cand in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")):
        if not cand or not Path(cand).is_file():
            continue
        try:
            res = subprocess.run([cand, "--version"], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                return cand
        except OSError:
            continue
    return None


def test_staged_runner_uses_lf_only_valid_bash_and_enforces_colab_rules():
    raw = STAGED.read_bytes()
    assert b"\r" not in raw, "staged runner must use LF line endings (Colab rule 17 / DKV CR rule)"
    text = raw.decode("utf-8")
    assert "pkill -f" not in text, "must kill background logger by PID, never pkill -f (paid-gpu-run-rules #3)"
    assert "MIN_VRAM_MIB" in text and "nvidia-smi" in text, "must check GPU VRAM immediately before setup (Colab rule 11)"
    assert "smoke12" in text and "--max-steps 12" in text and "--verify-export" in text, "must run 12-step peak smoke before full run (Colab rules 2, 15)"
    assert "STATUS.json" in text and "DONE" in text, "must emit STATUS.json and DONE markers (Colab rule 12)"
    assert "rm -f \"$RUN_ROOT/DONE\"" in text, "must clear stale DONE on restart/resume"
    assert "trap 'FINAL_STATE=\"failed sigterm\"" in text, "must handle SIGTERM so cleanup writes DONE on preemption"
    assert "provenance.txt" in text, "must record commit/GPU/package provenance (Colab rule 18)"
    assert "MAX_USD" in text and "MAX_SESSION_MIN" in text, "must cap total session in minutes and dollars (Colab rule 5)"
    assert "git status --porcelain" in text, "must enforce committed code only (Colab rule 7)"
    assert "runner.pid" in text, "must record runner.pid so backup puller detects silent runner death (MIP 1.8)"
    assert "sha256sum" in text, "must record code and data sha256 in provenance.txt (DKV Rev 4 / Colab rule 21)"
    assert "--model \"$MODEL\"" in text, "must forward MODEL override to run_lora.py"
    assert "MIN_HOST_RAM_GB" in text and "MIN_WORK_FREE_GB" in text and "MIN_ROOT_FREE_GB" in text, "must check host RAM and disk space before setup"
    assert "query-compute-apps" in text, "must verify zero stray GPU processes before starting (Colab rule 16)"
    assert "fused=True" in text and "is_bf16_supported" in text, "must smoke-test CUDA bf16 + fused AdamW before downloading 42 GiB"
    assert "EXPECT_TRAIN_SHA256" in text and "EXPECT_VAL_SHA256" in text, "must verify dataset SHA-256 on the pod"
    assert "train.check_dataset" in text and "--forbid-empty-thinking" in text, "must run check_dataset on the pod before training"
    assert "test_torch_ops.py" in text, "must run torch unit tests on the pod's real PyTorch stack"
    bash = _usable_bash()
    if bash:
        res = subprocess.run([bash, "-n", STAGED.as_posix()], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr


def test_backup_puller_includes_preflight_and_smoke_gate_logs():
    from train.pod_backup_pull import PLAIN_TELEMETRY_FILES

    for required in ("preflight.log", "preflight.rc", "smoke_gate.log", "smoke_gate.rc", "freeze.txt", "driver.log"):
        assert required in PLAIN_TELEMETRY_FILES, f"missing {required} in PLAIN_TELEMETRY_FILES"


def test_smoke_gate_passes_valid_probe_and_rejects_broken_ones(tmp_path):
    from train.pod_backup_pull import evaluate_smoke_report

    out = tmp_path / "smoke12"
    (out / "adapter").mkdir(parents=True)
    (out / "adapter_gguf").mkdir(parents=True)
    (out / "adapter" / "adapter_config.json").write_text('{"r": 16, "lora_alpha": 16}', encoding="utf-8")
    (out / "adapter" / "adapter_model.safetensors").write_bytes(b"SAFE" + b"\x00" * 16)
    (out / "adapter_gguf" / "Qwen4-35B-A3B-lora-f16.gguf").write_bytes(b"GGUF" + b"\x00" * 16)

    good = {
        "done": True,
        "exported": True,
        "tokens": 18_614_389,
        "frozen_outside_text_count": 0,
        "lora_modules": {"q_proj": 10, "k_proj": 10, "v_proj": 10, "o_proj": 10, "in_proj_qkv": 30, "in_proj_z": 30, "out_proj": 30},
        "speed_from_step": 3,
        "speed_steps": 10,
        "seconds_per_token": 0.00038,
        "peak_gb": 78.2,
        "eval_probe": 1.12,
        "log": [{"step": i, "loss": 1.2, "grad_norm": 0.4} for i in range(1, 13)],
    }
    (out / "report.json").write_text(json.dumps(good), encoding="utf-8")
    assert evaluate_smoke_report(out, max_peak_gb=88.0, max_projected_min=200.0) == []

    # High VRAM peak must fail gate
    (out / "report.json").write_text(json.dumps(dict(good, peak_gb=91.5)), encoding="utf-8")
    assert any("peak_gb" in e for e in evaluate_smoke_report(out, max_peak_gb=88.0))

    # Compile-only speed probe must fail gate
    (out / "report.json").write_text(json.dumps(dict(good, speed_from_step=1, speed_steps=1)), encoding="utf-8")
    assert any("speed" in e for e in evaluate_smoke_report(out, max_peak_gb=88.0))

    # Non-finite training loss or grad_norm in smoke must fail closed (DKV #97)
    (out / "report.json").write_text(json.dumps(dict(good, log=[{"step": 1, "loss": float("nan"), "grad_norm": 0.4}])), encoding="utf-8")
    assert any("non-finite" in e for e in evaluate_smoke_report(out, max_peak_gb=88.0))

    # Full-run budget projection exceeding cap must fail closed (DKV FIT=stage rule)
    (out / "report.json").write_text(json.dumps(dict(good, seconds_per_token=0.0015)), encoding="utf-8")
    assert any("projected" in e for e in evaluate_smoke_report(out, max_peak_gb=88.0, max_projected_min=200.0))

    # Smoke stopped early by deadline must fail closed
    (out / "report.json").write_text(json.dumps(dict(good, stopped_by_deadline_at_step=7)), encoding="utf-8")
    assert any("deadline" in e for e in evaluate_smoke_report(out, max_peak_gb=88.0))

    # Missing frozen_outside_text_count key must fail closed (not default to 0)
    no_frozen = {k: v for k, v in good.items() if k != "frozen_outside_text_count"}
    (out / "report.json").write_text(json.dumps(no_frozen), encoding="utf-8")
    assert any("frozen_outside_text_count" in e for e in evaluate_smoke_report(out, max_peak_gb=88.0))


def test_verify_final_artifacts_refuses_incomplete_adapter_before_pod_deletion(tmp_path):
    from train.pod_backup_pull import verify_final_artifacts

    full = tmp_path / "full"
    (full / "adapter").mkdir(parents=True)
    (full / "adapter_gguf").mkdir(parents=True)
    (full / "report.json").write_text('{"done": true, "exported": true}', encoding="utf-8")
    (full / "adapter" / "adapter_config.json").write_text('{"r": 16}', encoding="utf-8")
    # Missing weights & gguf -> must fail
    errs = verify_final_artifacts(tmp_path)
    assert any("adapter_model" in e for e in errs) and any("gguf" in e for e in errs)

    (full / "adapter" / "adapter_model.safetensors").write_bytes(b"SAFE1234")
    (full / "adapter_gguf" / "Qwen4-35B-A3B-lora-f16.gguf").write_bytes(b"GGUF1234")
    assert verify_final_artifacts(tmp_path) == []


def test_atomic_json_replace_keeps_prior_good_file_when_download_is_corrupt(tmp_path):
    from train.pod_backup_pull import atomic_install_json

    dest = tmp_path / "report.json"
    dest.write_text('{"step": 50}', encoding="utf-8")
    corrupt = tmp_path / "report.json.tmp"
    corrupt.write_text('{"step": 100', encoding="utf-8")
    assert not atomic_install_json(corrupt, dest)
    assert json.loads(dest.read_text(encoding="utf-8")) == {"step": 50}
    assert not corrupt.exists()

    fresh = tmp_path / "report.json.tmp"
    fresh.write_text('{"step": 100}', encoding="utf-8")
    assert atomic_install_json(fresh, dest)
    assert json.loads(dest.read_text(encoding="utf-8")) == {"step": 100}


def test_staged_runner_flags_match_run_lora_cli_parser():
    """MIP §1.4 / §1.16: every flag passed by run_pod_staged.sh must exist in train/run_lora.py."""
    staged_txt = STAGED.read_text(encoding="utf-8")
    lora_txt = (ROOT / "train" / "run_lora.py").read_text(encoding="utf-8")
    defined = set(re.findall(r'add_argument\(\s*"(--[a-z0-9-]+)"', lora_txt))
    for block in re.findall(r"train/run_lora\.py(.*?)(?:\n\n|\n#|\Z)", staged_txt, flags=re.DOTALL):
        used = set(re.findall(r"(--[a-z0-9-]+)", block))
        unknown = used - defined
        assert not unknown, f"run_pod_staged.sh passes unknown run_lora.py flags: {sorted(unknown)}"
