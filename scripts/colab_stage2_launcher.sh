#!/usr/bin/env bash
# Detached Colab A100 80GB launcher for MinosFT v5 Stage 2 (`Qwen4 v4` Iterative Self-Distillation).
# Complies with docs/agents/colab.md:
#   - Rule 11: Verifies GPU VRAM >= 70,000 MiB (A100 80GB) before loading weights
#   - Rule 12: Runs detached with START / DONE markers and persistent log
#   - Rule 15: Runs a 3-turn peak-load smoke probe (longest + multimodal) before launching full batch
#   - Rule 5:  Enforces --deadline-min ceiling
set -euo pipefail

WORK="${WORK:-/content}"
export HF_HOME="${HF_HOME:-$WORK/hf}"
export PIP_BREAK_SYSTEM_PACKAGES=1

INPUT_JSONL="${INPUT_JSONL:-$WORK/stage2_batch_input.jsonl}"
OUTPUT_JSONL="${OUTPUT_JSONL:-$WORK/stage2_outputs.jsonl}"
IMAGES_DIR="${IMAGES_DIR:-$WORK/images}"
ADAPTER_DIR="${ADAPTER_DIR:-$WORK/v4_adapter}"
DEADLINE_MIN="${DEADLINE_MIN:-240}"
BATCH_SIZE="${BATCH_SIZE:-32}"
IMG_BATCH_SIZE="${IMG_BATCH_SIZE:-12}"
MAX_BATCH_TOKENS="${MAX_BATCH_TOKENS:-96000}"
LOG_FILE="${LOG_FILE:-$WORK/stage2_run.log}"

# Unpack uploaded archives cleanly if present
if [ -f "$WORK/stage2_batch_input.jsonl.gz" ] && [ ! -f "$INPUT_JSONL" ]; then
  echo "[Unpack] Decompressing stage2_batch_input.jsonl.gz..."
  gzip -dc "$WORK/stage2_batch_input.jsonl.gz" > "$INPUT_JSONL"
fi
if ls "$WORK"/stage2_images*.tar >/dev/null 2>&1 && [ ! -d "$IMAGES_DIR" ]; then
  echo "[Unpack] Extracting stage2_images*.tar..."
  mkdir -p "$IMAGES_DIR"
  for tf in "$WORK"/stage2_images*.tar; do
    tar -xf "$tf" -C "$IMAGES_DIR"
  done
fi
if [ -f "$WORK/v4_adapter.tar.gz" ] && [ ! -d "$ADAPTER_DIR" ]; then
  echo "[Unpack] Extracting v4_adapter.tar.gz..."
  mkdir -p "$ADAPTER_DIR"
  tar -xzf "$WORK/v4_adapter.tar.gz" -C "$ADAPTER_DIR"
fi

# Rule 11: Check GPU VRAM immediately (stop if < 70,000 MiB when expecting A100 80GB)
VRAM_MIB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -n1 | tr -d ' ')
echo "[Check] Detected GPU VRAM: ${VRAM_MIB} MiB"
if [ "${ALLOW_40GB:-0}" != "1" ] && [ "${VRAM_MIB:-0}" -lt 70000 ]; then
  echo "[ABORT] GPU VRAM (${VRAM_MIB} MiB) < 70,000 MiB (colab.md Rule #11). Stop VM immediately!" >&2
  exit 2
fi

# Step 1: Install stack + fetch 4-bit Base Qwen4-35B-A3B if not already cached
if [ ! -f "$WORK/setup_out/freeze.txt" ]; then
  echo "[Setup] Running setup_vm.sh..."
  WORK="$WORK" bash "$WORK/setup_vm.sh"
fi

# Step 2: Mandatory 3-turn peak-load smoke probe (Rule #15)
SMOKE_OUT="$WORK/stage2_smoke.jsonl"
rm -f "$SMOKE_OUT"
echo "[Smoke] Running 3-turn peak-load smoke probe (longest + multimodal)..."
python -u "$WORK/colab_stage2_batch.py" \
  --input "$INPUT_JSONL" \
  --output "$SMOKE_OUT" \
  --images-dir "$IMAGES_DIR" \
  --adapter "$ADAPTER_DIR" \
  --batch-size "$BATCH_SIZE" \
  --img-batch-size "$IMG_BATCH_SIZE" \
  --max-batch-tokens "$MAX_BATCH_TOKENS" \
  --smoke-peak-load \
  --limit 3 \
  --deadline-min 25

SMOKE_N=$(wc -l < "$SMOKE_OUT" | tr -d ' ')
if [ "${SMOKE_N:-0}" -lt 3 ]; then
  echo "[ABORT] Smoke probe produced only ${SMOKE_N}/3 outputs. Check logs before running full batch." >&2
  exit 3
fi
echo "[Smoke] PASSED (${SMOKE_N}/3 peak-load turns). Starting detached full batch..."

# Step 3: Detached full Stage 2 batch with START / DONE markers (Rule #12)
nohup bash -c "
  set -euo pipefail
  echo '=== STAGE2_START $(date -u +%FT%TZ) ==='
  python -u '$WORK/colab_stage2_batch.py' \
    --input '$INPUT_JSONL' \
    --output '$OUTPUT_JSONL' \
    --images-dir '$IMAGES_DIR' \
    --adapter '$ADAPTER_DIR' \
    --batch-size '$BATCH_SIZE' \
    --img-batch-size '$IMG_BATCH_SIZE' \
    --max-batch-tokens '$MAX_BATCH_TOKENS' \
    --deadline-min '$DEADLINE_MIN'
  echo '=== STAGE2_DONE $(date -u +%FT%TZ) ==='
" > "$LOG_FILE" 2>&1 &

echo "[Launched] PID=$! | log=$LOG_FILE | output=$OUTPUT_JSONL"
echo "[Reminder] Copy $OUTPUT_JSONL back to PC every 15 minutes (colab.md Rule #14) and stop VM immediately after STAGE2_DONE!"
