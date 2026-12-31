#!/usr/bin/env python3
"""Colab-rules-compliant smoke gate validator + periodic RunPod backup puller (#120).

Adapted from `docs/agents/colab.md` (rules 2, 12, 13, 14, 15, 19), MIP §1.8, and DKV Rev 4 / #97:
- `evaluate_smoke_report`: fail-closed gate between Stage 1 (12-step peak smoke) and Stage 2 (full run).
- `atomic_install_json`: validates complete JSON + retries transient Windows locks before replacing destination.
- `pull_dir_atomic`: stages `scp -r` into a fresh non-existent temp folder to prevent OpenSSH nesting/flattening
  bugs and half-transferred checkpoints, swapping atomically only on rc=0.
- `verify_final_artifacts`: refuses to print `STOP & DELETE POD NOW!` on `DONE=ok` unless the trained adapter,
  GGUF export, and final `report.json` (`done=True`, `exported=True`) are verified locally on PC.
"""
from __future__ import annotations

import argparse
import json
import math
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from train.chat_mask import ADAPTER_MODULES  # noqa: E402

PLAIN_TELEMETRY_FILES = (
    "provenance.txt",
    "freeze.txt",
    "gpu.csv",
    "runner.pid",
    "driver.log",
    "setup.log",
    "setup.rc",
    "preflight.log",
    "preflight.rc",
    "smoke12.log",
    "smoke12.rc",
    "smoke_gate.log",
    "smoke_gate.rc",
    "full.log",
    "full.rc",
)


def evaluate_smoke_report(
    smoke_dir: Path,
    *,
    max_peak_gb: float = 88.0,
    min_speed_steps: int = 8,
    max_projected_min: float | None = None,
) -> list[str]:
    """Validate Stage 1 peak-load smoke output before allowing Stage 2 (full run) to spend GPU time."""
    errs: list[str] = []
    rep_path = smoke_dir / "report.json"
    if not rep_path.is_file():
        return [f"missing {rep_path}"]
    try:
        rep: dict[str, Any] = json.loads(rep_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"unreadable report.json: {exc}"]

    if not rep.get("done"):
        errs.append("done is not True")
    if not rep.get("exported"):
        errs.append("exported is not True")
    if rep.get("stopped_by_deadline_at_step") is not None:
        errs.append(f"smoke hit deadline early at step {rep.get('stopped_by_deadline_at_step')}")
    if rep.get("frozen_outside_text_count") != 0:
        errs.append(f"frozen_outside_text_count={rep.get('frozen_outside_text_count')!r} != 0")
    if rep.get("lora_modules") != ADAPTER_MODULES:
        errs.append(f"lora_modules={rep.get('lora_modules')} != {ADAPTER_MODULES}")

    s_from = int(rep.get("speed_from_step") or 0)
    s_steps = int(rep.get("speed_steps") or 0)
    spt = rep.get("seconds_per_token")
    if s_from < 3 or s_steps < min_speed_steps or not isinstance(spt, (int, float)) or not math.isfinite(spt) or spt <= 0:
        errs.append(f"invalid speed probe: speed_from_step={s_from}, speed_steps={s_steps}, seconds_per_token={spt}")
    elif max_projected_min is not None:
        tokens = rep.get("tokens")
        if not isinstance(tokens, (int, float)) or tokens <= 0:
            errs.append(f"missing/invalid tokens={tokens!r} for full-run budget projection")
        else:
            proj_min = (float(tokens) * float(spt)) / 60.0
            if proj_min > max_projected_min:
                errs.append(f"projected full-run train time {proj_min:.1f}m exceeds cap {max_projected_min:.1f}m (DKV FIT=stage rule)")

    peak = rep.get("peak_gb")
    if not isinstance(peak, (int, float)) or not math.isfinite(peak) or peak >= max_peak_gb:
        errs.append(f"peak_gb={peak} exceeds headroom cap {max_peak_gb}")

    ev = rep.get("eval_probe")
    if not isinstance(ev, (int, float)) or not math.isfinite(ev):
        errs.append(f"eval_probe={ev} is not finite")

    for entry in rep.get("log") or []:
        for field in ("loss", "grad_norm"):
            val = entry.get(field)
            if val is not None and (not isinstance(val, (int, float)) or not math.isfinite(val)):
                errs.append(f"non-finite {field}={val} at step {entry.get('step')}")

    adapter_cfg = smoke_dir / "adapter" / "adapter_config.json"
    if not adapter_cfg.is_file() or adapter_cfg.stat().st_size == 0:
        errs.append("missing or empty adapter/adapter_config.json")
    adapter_weights = list((smoke_dir / "adapter").glob("adapter_model.*")) if (smoke_dir / "adapter").is_dir() else []
    if not adapter_weights or all(p.stat().st_size == 0 for p in adapter_weights):
        errs.append("missing or empty adapter/adapter_model.*")
    gguf_files = list((smoke_dir / "adapter_gguf").glob("*.gguf")) if (smoke_dir / "adapter_gguf").is_dir() else []
    if not gguf_files or all(p.stat().st_size == 0 for p in gguf_files):
        errs.append("missing or empty adapter_gguf/*.gguf")
    return errs


def verify_final_artifacts(local_dir: Path) -> list[str]:
    """Verify trained adapter, GGUF export, and completed report.json exist locally before approving pod deletion."""
    errs: list[str] = []
    full_dir = local_dir / "full"
    rep_p = full_dir / "report.json"
    if not rep_p.is_file():
        errs.append("missing full/report.json")
    else:
        try:
            rep = json.loads(rep_p.read_text(encoding="utf-8"))
            if not rep.get("done"):
                errs.append("full/report.json done is not True")
            if not rep.get("exported"):
                errs.append("full/report.json exported is not True")
        except Exception as exc:
            errs.append(f"corrupt full/report.json: {exc}")

    cfg = full_dir / "adapter" / "adapter_config.json"
    if not cfg.is_file() or cfg.stat().st_size == 0:
        errs.append("missing/empty full/adapter/adapter_config.json")
    weights = list((full_dir / "adapter").glob("adapter_model.*")) if (full_dir / "adapter").is_dir() else []
    if not weights or all(p.stat().st_size == 0 for p in weights):
        errs.append("missing/empty full/adapter/adapter_model.*")
    ggufs = list((full_dir / "adapter_gguf").glob("*.gguf")) if (full_dir / "adapter_gguf").is_dir() else []
    if not ggufs or all(p.stat().st_size == 0 for p in ggufs):
        errs.append("missing/empty full/adapter_gguf/*.gguf")
    return errs


def atomic_install_json(tmp_path: Path, dest_path: Path) -> bool:
    """Validate `tmp_path` as complete JSON before replacing `dest_path`; retry transient Windows file locks."""
    if not tmp_path.is_file():
        return False
    try:
        json.loads(tmp_path.read_text(encoding="utf-8"))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return False
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            tmp_path.replace(dest_path)
            return True
        except OSError:
            if attempt < 2:
                time.sleep(0.25)
    tmp_path.unlink(missing_ok=True)
    return False


def _scp_pull(host: str, port: int, key: str | None, remote: str, local: Path, *, recursive: bool = False, timeout: int = 120) -> bool:
    local.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["scp", "-P", str(port), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=accept-new"]
    if key:
        cmd.extend(["-i", key])
    if recursive:
        cmd.append("-r")
    cmd.extend([f"{host}:{remote}", str(local)])
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        ok = res.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        ok = False
    if not ok and not recursive:
        local.unlink(missing_ok=True)
    return ok


def pull_dir_atomic(host: str, port: int, key: str | None, remote_dir: str, dest_dir: Path, *, timeout: int = 300) -> bool:
    """Pull `remote_dir` into a fresh non-existent temp path and swap atomically on rc=0 (prevents scp -r nesting/partial pulls)."""
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = dest_dir.with_name(f".{dest_dir.name}.tmp")
    shutil.rmtree(tmp_dir, ignore_errors=True)
    ok = _scp_pull(host, port, key, remote_dir, tmp_dir, recursive=True, timeout=timeout)
    if not ok or not tmp_dir.is_dir():
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return False
    shutil.rmtree(dest_dir, ignore_errors=True)
    tmp_dir.replace(dest_dir)
    return True


def _ssh_exec(host: str, port: int, key: str | None, remote_cmd: str, *, timeout: int = 30) -> tuple[bool, str]:
    cmd = ["ssh", "-p", str(port), "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=accept-new"]
    if key:
        cmd.extend(["-i", key])
    cmd.extend([host, remote_cmd])
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.returncode == 0, res.stdout.strip()
    except Exception as exc:
        return False, str(exc)


def _pull_reports_and_logs(host: str, port: int, key: str | None, remote_root: str, local_dir: Path, ts_tag: str) -> None:
    for rel in ("STATUS.json", "smoke12/report.json", "full/report.json"):
        tmp = local_dir / (rel + ".tmp")
        if _scp_pull(host, port, key, f"{remote_root}/{rel}", tmp):
            if atomic_install_json(tmp, local_dir / rel) and rel.endswith("report.json"):
                hist_dir = local_dir / "history"
                hist_dir.mkdir(parents=True, exist_ok=True)
                (hist_dir / f"{ts_tag}-{rel.replace('/', '_')}").write_bytes((local_dir / rel).read_bytes())
                snaps = sorted(hist_dir.glob(f"*-{rel.replace('/', '_')}"))
                for old in snaps[:-10]:
                    old.unlink(missing_ok=True)
    for rel in PLAIN_TELEMETRY_FILES:
        _scp_pull(host, port, key, f"{remote_root}/{rel}", local_dir / rel)


def pull_once(host: str, port: int, key: str | None, remote_root: str, local_dir: Path, *, pull_checkpoints: bool = True) -> str:
    """Pull status, reports, logs, and optionally latest completed checkpoint/adapters. Returns 'DONE', 'RUNNING', 'DEAD', or 'UNKNOWN'."""
    qroot = shlex.quote(remote_root)
    ok, probe_out = _ssh_exec(
        host,
        port,
        key,
        f"test -d {qroot} && echo DIR_OK; "
        f"test -f {qroot}/DONE && echo HAS_DONE; "
        f"if [ -f {qroot}/runner.pid ]; then kill -0 $(cat {qroot}/runner.pid) 2>/dev/null && echo RUNNER_ALIVE || echo RUNNER_DEAD; fi",
    )
    if not ok:
        print(f"[UNKNOWN] {time.strftime('%H:%M:%S')} SSH status call failed (never assume finished): {probe_out}", flush=True)
        return "UNKNOWN"
    if "DIR_OK" not in probe_out:
        print(f"[UNKNOWN] {time.strftime('%H:%M:%S')} Remote directory missing: {remote_root}", flush=True)
        return "UNKNOWN"

    # Guard against stale local DONE from an earlier failed attempt
    done_file = local_dir / "DONE"
    if "HAS_DONE" not in probe_out and done_file.is_file():
        done_file.unlink(missing_ok=True)

    ts_tag = time.strftime("%Y%m%d-%H%M%S")
    _pull_reports_and_logs(host, port, key, remote_root, local_dir, ts_tag)

    # Pull latest COMPLETED checkpoint (only once trainer_state.json exists, preventing half-written pulls)
    if pull_checkpoints:
        ok_ck, ck_state = _ssh_exec(
            host,
            port,
            key,
            f"ls -1dt {qroot}/full/state/checkpoint-*/trainer_state.json 2>/dev/null | head -n 1 || true",
        )
        if ok_ck and ck_state:
            remote_ck = str(Path(ck_state).parent).replace("\\", "/")
            base = Path(remote_ck).name
            dest_ck = local_dir / "full" / "state" / base
            if not (dest_ck / "trainer_state.json").is_file():
                print(f"[BACKUP] Pulling completed checkpoint {base}...", flush=True)
                pull_dir_atomic(host, port, key, remote_ck, dest_ck, timeout=300)

    # Re-check remote DONE cleanly (and re-pull final reports/logs AFTER DONE so nothing is stale!)
    if "HAS_DONE" in probe_out or _scp_pull(host, port, key, f"{remote_root}/DONE", done_file):
        if "HAS_DONE" in probe_out:
            _scp_pull(host, port, key, f"{remote_root}/DONE", done_file)
        if done_file.is_file():
            done_txt = done_file.read_text(encoding="utf-8", errors="replace").strip()
            # Re-pull final reports & logs after DONE appeared to close any completion race
            _pull_reports_and_logs(host, port, key, remote_root, local_dir, ts_tag + "_final")
            ok_full_ad = pull_dir_atomic(host, port, key, f"{remote_root}/full/adapter", local_dir / "full" / "adapter", timeout=300)
            ok_full_gg = pull_dir_atomic(host, port, key, f"{remote_root}/full/adapter_gguf", local_dir / "full" / "adapter_gguf", timeout=300)
            pull_dir_atomic(host, port, key, f"{remote_root}/smoke12/adapter", local_dir / "smoke12" / "adapter", timeout=180)
            pull_dir_atomic(host, port, key, f"{remote_root}/smoke12/adapter_gguf", local_dir / "smoke12" / "adapter_gguf", timeout=180)

            if done_txt.startswith("ok"):
                missing = verify_final_artifacts(local_dir)
                if not ok_full_ad or not ok_full_gg or missing:
                    print(
                        f"[RETRY] {time.strftime('%H:%M:%S')} Remote DONE=ok but final artifact pull incomplete "
                        f"(ad={ok_full_ad}, gguf={ok_full_gg}, missing={missing}) — DO NOT DELETE POD YET!",
                        flush=True,
                    )
                    return "UNKNOWN"
            print(f"[DONE] {time.strftime('%H:%M:%S')} Remote DONE={done_txt!r} — final pull verified. STOP & DELETE POD NOW!", flush=True)
            return "DONE"

    if "RUNNER_DEAD" in probe_out and "HAS_DONE" not in probe_out:
        (local_dir / "RUNNER_DEAD").write_text(f"detected at {ts_tag}\n", encoding="utf-8")
        print(f"[ALERT] {time.strftime('%H:%M:%S')} Remote runner PID is DEAD without DONE — check logs and STOP POD NOW!", flush=True)
        return "DEAD"

    status_p = local_dir / "STATUS.json"
    st = json.loads(status_p.read_text(encoding="utf-8")) if status_p.is_file() else {}
    print(f"[OK] {time.strftime('%H:%M:%S')} Pull complete; stage={st.get('stage', '?')} state={st.get('state', '?')}", flush=True)
    return "RUNNING"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Smoke-gate validator and periodic RunPod backup puller")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pg = sub.add_parser("check-smoke", help="Validate Stage 1 smoke report.json and exported artifacts")
    pg.add_argument("smoke_dir", type=Path)
    pg.add_argument("--max-peak-gb", type=float, default=88.0)
    pg.add_argument("--min-speed-steps", type=int, default=8)
    pg.add_argument("--max-projected-min", type=float, default=220.0)
    pg.add_argument("--usd-per-hour", type=float, default=3.19)

    pp = sub.add_parser("pull", help="Pull RunPod training telemetry, reports, and checkpoints periodically")
    pp.add_argument("--host", required=True, help="user@ip")
    pp.add_argument("--port", type=int, default=22)
    pp.add_argument("--key", default=None)
    pp.add_argument("--remote-root", default="/workspace/swe_minerva_v5_2")
    pp.add_argument("--local-dir", type=Path, required=True)
    pp.add_argument("--every-min", type=float, default=15.0)
    pp.add_argument("--once", action="store_true")
    pp.add_argument("--no-checkpoints", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "check-smoke":
        errs = evaluate_smoke_report(
            args.smoke_dir,
            max_peak_gb=args.max_peak_gb,
            min_speed_steps=args.min_speed_steps,
            max_projected_min=args.max_projected_min,
        )
        rep_p = args.smoke_dir / "report.json"
        if rep_p.is_file():
            try:
                rep = json.loads(rep_p.read_text(encoding="utf-8"))
                if rep.get("tokens") and rep.get("seconds_per_token"):
                    proj_m = (float(rep["tokens"]) * float(rep["seconds_per_token"])) / 60.0
                    proj_usd = (proj_m / 60.0) * args.usd_per_hour
                    print(
                        f"PROJECTION: full_train_min={proj_m:.1f}m projected_train_usd=${proj_usd:.2f} "
                        f"(spt={rep['seconds_per_token']:.6f} peak_gb={rep.get('peak_gb')})",
                        flush=True,
                    )
            except Exception:
                pass
        if errs:
            print("SMOKE_GATE_FAILED:", "; ".join(errs), file=sys.stderr)
            return 2
        print("SMOKE_GATE_PASSED")
        return 0

    while True:
        state = pull_once(
            args.host,
            args.port,
            args.key,
            args.remote_root,
            args.local_dir,
            pull_checkpoints=not args.no_checkpoints,
        )
        if args.once or state == "DONE":
            return 0
        time.sleep(max(30.0, args.every_min * 60.0))


if __name__ == "__main__":
    raise SystemExit(main())
