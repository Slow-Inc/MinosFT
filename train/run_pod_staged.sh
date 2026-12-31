#!/usr/bin/env bash
# Detached staged RunPod runner enforcing MinosFT Colab & paid-GPU rules (#120).
# Stages in ONE pod session: setup -> smoke12 (peak-VRAM + speed + export gate) -> full (1 epoch).
# Enforces: committed-code check (rule 7), VRAM gate (rule 11), 15s nvidia-smi telemetry,
# session-wide minute & USD limits (rule 5), per-stage start/rc/log + STATUS.json + DONE markers (rule 12).
set -euo pipefail

WORK="${WORK:-/workspace}"
RUN_ROOT="${RUN_ROOT:-$WORK/swe_minerva_v5_2}"
DATA_REPO="${DATA_REPO:-HayateOtsu/minosft-r2g}"
DATA_SUBDIR="${DATA_SUBDIR:-SWE-Minerva-v5.2}"
MODEL="${MODEL:-unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit}"
USD_PER_HOUR="${USD_PER_HOUR:-3.19}"
MAX_USD="${MAX_USD:-10.90}"
MAX_SESSION_MIN="${MAX_SESSION_MIN:-205}"
SMOKE_BUDGET_MIN="${SMOKE_BUDGET_MIN:-20}"
MIN_VRAM_MIB="${MIN_VRAM_MIB:-90000}"
MIN_HOST_RAM_GB="${MIN_HOST_RAM_GB:-48}"
MIN_WORK_FREE_GB="${MIN_WORK_FREE_GB:-60}"
MIN_ROOT_FREE_GB="${MIN_ROOT_FREE_GB:-5}"
MAX_PEAK_GB="${MAX_PEAK_GB:-88.0}"
MAX_PROJECTED_MIN="${MAX_PROJECTED_MIN:-220}"
RANK="${RANK:-16}"
LR="${LR:-1e-4}"
ACCUMULATE="${ACCUMULATE:-4}"
OPTIM="${OPTIM:-adamw_torch_fused}"
EVAL_STEPS="${EVAL_STEPS:-100}"
SAVE_EVERY="${SAVE_EVERY:-50}"
EXPECT_TRAIN_SHA256="${EXPECT_TRAIN_SHA256:-e085340a52da62d2c272a0e330ddef8f1358cbb02b7c540074c3f598089e67c8}"
EXPECT_VAL_SHA256="${EXPECT_VAL_SHA256:-edf53fd8eaf313ea008aa323b10a7bb4542369539465063be68ade3f3270edd7}"
EXPECT_IDS="${EXPECT_IDS:-f32eed95e74012fc0018692e5631a3ff74fb2d2c9fade68b01316ed4c752f59b}"
EXPECT_PICTURE_IDS="${EXPECT_PICTURE_IDS:-eddc65eedfe9460b11044c1127bbcce4c186febcb36770e01a86bb6187d58055}"

export HF_HOME="${HF_HOME:-$WORK/hf}"
export PIP_BREAK_SYSTEM_PACKAGES=1

mkdir -p "$RUN_ROOT"
rm -f "$RUN_ROOT/DONE" "$RUN_ROOT/DONE.tmp"
echo $$ > "$RUN_ROOT/runner.pid"
SESSION_START_TS=$(date +%s)
GPU_LOGGER_PID=""
FINAL_STATE="failed init"

write_status() {
  local stage="$1" state="$2"
  local now_ts
  now_ts=$(date +%s)
  cat > "$RUN_ROOT/STATUS.json.tmp" <<EOF
{
  "stage": "$stage",
  "state": "$state",
  "timestamp_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "elapsed_min": $(( (now_ts - SESSION_START_TS) / 60 )),
  "usd_per_hour": $USD_PER_HOUR,
  "max_usd": $MAX_USD,
  "max_session_min": $MAX_SESSION_MIN
}
EOF
  mv "$RUN_ROOT/STATUS.json.tmp" "$RUN_ROOT/STATUS.json"
}

cleanup() {
  local rc=$?
  if [ -n "$GPU_LOGGER_PID" ]; then
    kill "$GPU_LOGGER_PID" 2>/dev/null || true
  fi
  # Write STATUS.json BEFORE atomically publishing DONE so the backup puller never reads a stale STATUS/report
  if [ "$rc" -eq 0 ] && [ "$FINAL_STATE" = "ok" ]; then
    write_status "done" "ok"
    echo "ok $(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$RUN_ROOT/DONE.tmp"
  else
    write_status "done" "$FINAL_STATE"
    echo "$FINAL_STATE rc=$rc $(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$RUN_ROOT/DONE.tmp"
  fi
  mv "$RUN_ROOT/DONE.tmp" "$RUN_ROOT/DONE"
  echo "[STAGED] Finished ($FINAL_STATE, rc=$rc). STOP & DELETE POD NOW."
}
trap 'FINAL_STATE="failed sigterm"; exit 143' TERM
trap 'FINAL_STATE="failed sigint"; exit 130' INT
trap cleanup EXIT

# Rule 7: committed code only (never train from uncommitted edits on a paid GPU)
if [ -d .git ]; then
  DIRTY=$(git status --porcelain)
  if [ -n "$DIRTY" ]; then
    FINAL_STATE="failed dirty_git_tree"
    echo "ERROR: working tree has uncommitted changes (Colab rule 7):" >&2
    echo "$DIRTY" >&2
    exit 3
  fi
fi

# Rule 11: verify GPU VRAM immediately before spending time on setup/downloads (pipefail/SIGPIPE-safe awk)
GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | awk 'NR==1{print; exit}' | xargs)
GPU_VRAM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | awk 'NR==1{print; exit}' | xargs)
if [ -z "$GPU_VRAM" ] || [ "$GPU_VRAM" -lt "$MIN_VRAM_MIB" ]; then
  FINAL_STATE="failed wrong_gpu_vram_${GPU_VRAM:-0}MiB"
  echo "ERROR: GPU '$GPU_NAME' has ${GPU_VRAM:-0} MiB < MIN_VRAM_MIB=$MIN_VRAM_MIB (Colab rule 11). Stop pod now." >&2
  exit 4
fi

# Rule 16: single GPU job per VM — refuse to start if another compute process already occupies the card
STRAY_GPU=$(nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader | awk 'NF' || true)
if [ -n "$STRAY_GPU" ]; then
  FINAL_STATE="failed stray_gpu_process"
  echo "ERROR: GPU already occupied before start (Colab rule 16):" >&2
  echo "$STRAY_GPU" >&2
  exit 4
fi

# Host RAM & disk space checks BEFORE downloading 42 GiB weights
HOST_RAM_GB=$(awk '/MemTotal:/ {print int($2/1024/1024)}' /proc/meminfo)
if [ -z "$HOST_RAM_GB" ] || [ "$HOST_RAM_GB" -lt "$MIN_HOST_RAM_GB" ]; then
  FINAL_STATE="failed low_host_ram_${HOST_RAM_GB:-0}GB"
  echo "ERROR: host RAM ${HOST_RAM_GB:-0} GB < MIN_HOST_RAM_GB=$MIN_HOST_RAM_GB (Qwen4 n-gram table needs host RAM)." >&2
  exit 4
fi
REQ_WORK_GB="$MIN_WORK_FREE_GB"
if [ -f "$WORK/setup_out/setup.done" ]; then
  REQ_WORK_GB=20
fi
WORK_FREE_GB=$(df -BG --output=avail "$WORK" | awk 'NR==2{gsub(/G/,""); print int($1)}')
ROOT_FREE_GB=$(df -BG --output=avail / | awk 'NR==2{gsub(/G/,""); print int($1)}')
if [ -z "$WORK_FREE_GB" ] || [ "$WORK_FREE_GB" -lt "$REQ_WORK_GB" ]; then
  FINAL_STATE="failed low_work_disk_${WORK_FREE_GB:-0}GB"
  echo "ERROR: $WORK has only ${WORK_FREE_GB:-0} GB free (< ${REQ_WORK_GB} GB required)." >&2
  exit 4
fi
if [ -z "$ROOT_FREE_GB" ] || [ "$ROOT_FREE_GB" -lt "$MIN_ROOT_FREE_GB" ]; then
  FINAL_STATE="failed low_root_disk_${ROOT_FREE_GB:-0}GB"
  echo "ERROR: / has only ${ROOT_FREE_GB:-0} GB free (< ${MIN_ROOT_FREE_GB} GB required for pip/compile cache)." >&2
  exit 4
fi

# 2-second CUDA + native bf16 + fused AdamW sanity check BEFORE downloading 42 GiB weights
python3 - <<'PY' || { FINAL_STATE="failed cuda_bf16_fused_check"; exit 4; }
import torch
assert torch.cuda.is_available(), "CUDA not available"
assert torch.cuda.is_bf16_supported(including_emulation=False), "native bf16 not supported"
p = torch.nn.Parameter(torch.randn(8, 8, device="cuda", dtype=torch.bfloat16))
opt = torch.optim.AdamW([p], lr=1e-4, fused=True)
(p * p).sum().backward()
opt.step()
print("CUDA_BF16_FUSED_OK:", torch.cuda.get_device_name(0), "torch=", torch.__version__)
PY

# Paid-GPU rule #1: sample nvidia-smi utilization every 15s from the start (killed by PID in cleanup; resilient to transient errors)
(
  while true; do
    nvidia-smi --query-gpu=timestamp,utilization.gpu,utilization.memory,memory.used,power.draw --format=csv,noheader || true
    sleep 15
  done
) >> "$RUN_ROOT/gpu.csv" 2>&1 &
GPU_LOGGER_PID=$!

# Rule 18: record provenance (never write HF_TOKEN or secrets!)
{
  echo "started_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "git_commit=$(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "gpu_name=$GPU_NAME"
  echo "gpu_vram_mib=$GPU_VRAM"
  echo "data_repo=$DATA_REPO"
  echo "data_subdir=$DATA_SUBDIR"
  echo "model=$MODEL"
  echo "usd_per_hour=$USD_PER_HOUR"
  echo "max_usd=$MAX_USD"
  echo "max_session_min=$MAX_SESSION_MIN"
} > "$RUN_ROOT/provenance.txt"

# Compute hard session ceiling in minutes = min(MAX_SESSION_MIN, floor(60 * MAX_USD / USD_PER_HOUR))
HARD_LIMIT_MIN=$(python3 -c "
r, u, m = float('$USD_PER_HOUR'), float('$MAX_USD'), int('$MAX_SESSION_MIN')
assert r > 0 and u > 0 and m >= 60, f'invalid budget args: rate={r}, max_usd={u}, max_min={m}'
print(min(m, int(60.0 * u / r)))
")
if [ "$HARD_LIMIT_MIN" -lt 60 ]; then
  FINAL_STATE="failed invalid_budget_${HARD_LIMIT_MIN}m"
  echo "ERROR: computed HARD_LIMIT_MIN=$HARD_LIMIT_MIN < 60m." >&2
  exit 5
fi
echo "hard_limit_min=$HARD_LIMIT_MIN" >> "$RUN_ROOT/provenance.txt"

run_stage() {
  local name="$1"
  shift
  FINAL_STATE="failed $name"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$RUN_ROOT/${name}.start"
  write_status "$name" "running"
  set +e
  "$@" 2>&1 | while IFS= read -r line || [ -n "$line" ]; do printf '%(%s)T %s\n' -1 "$line"; done | tee -a "$RUN_ROOT/${name}.log"
  local rc=${PIPESTATUS[0]}
  set -e
  echo "$rc $(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$RUN_ROOT/${name}.rc"
  if [ "$rc" -ne 0 ]; then
    write_status "$name" "failed"
    echo "[STAGED] Stage $name failed with rc=$rc" >&2
    return "$rc"
  fi
  write_status "$name" "passed"
  return 0
}

# Stage 0: Setup & downloads (re-run if container disk packages were wiped on pod restart or DATA_SUBDIR missing)
DATA_DIR="$WORK/data/$DATA_SUBDIR"
if [ ! -f "$WORK/setup_out/setup.done" ] \
  || [ ! -f "$DATA_DIR/train.jsonl" ] \
  || [ ! -f "$DATA_DIR/val.jsonl" ] \
  || ! python3 -c "import unsloth, transformers, gguf; from transformers import Qwen4MoeForConditionalGeneration" 2>/dev/null; then
  run_stage "setup" env WORK="$WORK" DATA_REPO="$DATA_REPO" DATA_SUBDIR="$DATA_SUBDIR" MODEL="$MODEL" bash train/setup_vm.sh
  date -u +%Y-%m-%dT%H:%M:%SZ > "$WORK/setup_out/setup.done"
fi
cp "$WORK/setup_out/freeze.txt" "$RUN_ROOT/freeze.txt" 2>/dev/null || true

sha256sum train/run_lora.py train/chat_mask.py train/setup_vm.sh "$DATA_DIR/train.jsonl" "$DATA_DIR/val.jsonl" >> "$RUN_ROOT/provenance.txt"

# Stage 0b: Comprehensive pre-train preflight (SHA-256, images, pod torch tests, check_dataset with pod tokenizer)
if [ ! -f "$RUN_ROOT/preflight.rc" ] || ! grep -q '^0 ' "$RUN_ROOT/preflight.rc"; then
  cat > "$RUN_ROOT/preflight.py" <<'PY'
import hashlib, os, subprocess, sys
from pathlib import Path
from huggingface_hub import snapshot_download

data_dir = Path(os.environ["DATA_DIR"])
model = os.environ["MODEL"]

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

for fname, env_key in (("train.jsonl", "EXPECT_TRAIN_SHA256"), ("val.jsonl", "EXPECT_VAL_SHA256")):
    fp = data_dir / fname
    assert fp.is_file() and fp.stat().st_size > 0, f"missing/empty {fp}"
    got = sha256_file(fp)
    exp = os.environ.get(env_key, "").strip()
    if exp:
        assert got == exp, f"{fname} sha256 mismatch: got={got} expected={exp}"
    print(f"SHA256_OK {fname} {got}")

img_dir = data_dir / "images"
imgs = [p for p in img_dir.rglob("*") if p.is_file()] if img_dir.is_dir() else []
assert len(imgs) > 0, f"no images found in {img_dir}"
print(f"IMAGES_DIR_OK count={len(imgs)}")

# Run training unit tests against the pod's real PyTorch + CUDA stack
if subprocess.run([sys.executable, "-c", "import pytest"], capture_output=True).returncode != 0:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pytest"], check=True)
subprocess.run(
    [sys.executable, "-m", "pytest", "-q", "tests/test_chat_mask.py", "tests/test_torch_ops.py", "tests/test_pod_runner.py"],
    check=True,
)
print("POD_PYTEST_OK")

# Full check_dataset using the pod's exact downloaded tokenizer-compat/ + images + --forbid-empty-thinking
tok_dir = Path(snapshot_download(model, allow_patterns=["tokenizer-compat/*"])) / "tokenizer-compat"
cmd = [
    sys.executable, "-m", "train.check_dataset",
    str(tok_dir), "32768",
    str(data_dir / "train.jsonl"), str(data_dir / "val.jsonl"),
    "--images", str(img_dir), "--forbid-empty-thinking",
]
res = subprocess.run(cmd, capture_output=True, text=True)
print(res.stdout, end="")
if res.stderr:
    print(res.stderr, end="", file=sys.stderr)
assert res.returncode == 0, f"check_dataset failed with rc={res.returncode}"

exp_ids = os.environ.get("EXPECT_IDS", "").strip()
exp_pic = os.environ.get("EXPECT_PICTURE_IDS", "").strip()
if exp_ids:
    assert f"train.jsonl ids {exp_ids}" in res.stdout, "train.jsonl ids mismatch on pod tokenizer"
if exp_pic:
    assert f"train.jsonl picture ids {exp_pic}" in res.stdout, "train.jsonl picture ids mismatch on pod tokenizer"
print("CHECK_DATASET_POD_OK")
PY
  run_stage "preflight" env \
    DATA_DIR="$DATA_DIR" MODEL="$MODEL" RUN_ROOT="$RUN_ROOT" \
    EXPECT_TRAIN_SHA256="$EXPECT_TRAIN_SHA256" EXPECT_VAL_SHA256="$EXPECT_VAL_SHA256" \
    EXPECT_IDS="$EXPECT_IDS" EXPECT_PICTURE_IDS="$EXPECT_PICTURE_IDS" \
    python3 -u "$RUN_ROOT/preflight.py"
fi

# Stage 1: Peak-load 12-step smoke test + speed probe + GGUF export verification (Colab rules 2, 15)
if [ ! -f "$RUN_ROOT/smoke_gate.rc" ] || ! grep -q '^0 ' "$RUN_ROOT/smoke_gate.rc"; then
  run_stage "smoke12" python3 -u -X faulthandler train/run_lora.py \
    --model "$MODEL" \
    --data "$DATA_DIR/train.jsonl" \
    --val "$DATA_DIR/val.jsonl" \
    --images "$DATA_DIR/images" \
    --out "$RUN_ROOT/smoke12" \
    --max-tokens 32768 --epochs 1 --max-steps 12 --verify-export \
    --deadline-min "$SMOKE_BUDGET_MIN" \
    --offload-layers 0 --optim "$OPTIM" --balance-lengths \
    --rank "$RANK" --lr "$LR" --accumulate "$ACCUMULATE" \
    --usd-per-hour "$USD_PER_HOUR" \
    --expect-ids "$EXPECT_IDS" \
    --expect-picture-ids "$EXPECT_PICTURE_IDS"

  # Hard gate: Stage 2 NEVER starts unless smoke12 passes every check + full-run budget projection (DKV FIT=stage)
  run_stage "smoke_gate" python3 train/pod_backup_pull.py check-smoke "$RUN_ROOT/smoke12" \
    --max-peak-gb "$MAX_PEAK_GB" --max-projected-min "$MAX_PROJECTED_MIN" --usd-per-hour "$USD_PER_HOUR"
fi

# Stage 2: Full 1-epoch run bounded by remaining session time/USD budget (leaving 12m for export & pull)
ELAPSED_MIN=$(( ($(date +%s) - SESSION_START_TS) / 60 ))
REMAINING_DEADLINE_MIN=$(( HARD_LIMIT_MIN - ELAPSED_MIN - 12 ))
REMAINING_TRAIN_MIN=$(( REMAINING_DEADLINE_MIN - 10 ))
if [ "$REMAINING_TRAIN_MIN" -lt 30 ]; then
  FINAL_STATE="failed insufficient_budget_${REMAINING_TRAIN_MIN}m"
  echo "ERROR: only ${REMAINING_TRAIN_MIN}m left in session budget ($HARD_LIMIT_MIN m cap); refusing Stage 2." >&2
  exit 5
fi

run_stage "full" python3 -u -X faulthandler train/run_lora.py \
  --model "$MODEL" \
  --data "$DATA_DIR/train.jsonl" \
  --val "$DATA_DIR/val.jsonl" \
  --images "$DATA_DIR/images" \
  --out "$RUN_ROOT/full" \
  --max-tokens 32768 --epochs 1 \
  --fit "$RUN_ROOT/smoke12/report.json" \
  --train-min "$REMAINING_TRAIN_MIN" \
  --deadline-min "$REMAINING_DEADLINE_MIN" \
  --save-every "$SAVE_EVERY" --eval-steps "$EVAL_STEPS" \
  --offload-layers 0 --optim "$OPTIM" --balance-lengths --resume \
  --rank "$RANK" --lr "$LR" --accumulate "$ACCUMULATE" \
  --usd-per-hour "$USD_PER_HOUR" \
  --expect-ids "$EXPECT_IDS" \
  --expect-picture-ids "$EXPECT_PICTURE_IDS"

FINAL_STATE="ok"
