#!/usr/bin/env bash
# Install the training stack on a rented GPU machine and download the 4-bit weights with their vision tower (#12, #100).
# Versions follow Unsloth's Qwen4 notebook. WORK is where the machine keeps large files: /workspace on RunPod, /content on Colab.
set -euo pipefail
WORK=${WORK:-/workspace}; OUT=${OUT:-$WORK/setup_out}; MODEL=${MODEL:-unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit}
export HF_HOME=${HF_HOME:-$WORK/hf}  # 42 GiB of weights: not on the small system disk
mkdir -p "$OUT"
nvidia-smi --query-gpu=name,memory.total --format=csv | tee "$OUT/gpu.csv"; free -g; df -h "$WORK"
pip install -q sentencepiece protobuf "datasets>=4.7.0,<5.0.0" "huggingface_hub>=0.34.0" hf_transfer tiktoken pillow
pip install -q --no-deps bitsandbytes accelerate peft triton "unsloth>=2026.12.4" "unsloth_zoo>=2026.12.3"
unsloth install-kernels || echo "install-kernels failed: $?"
pip install -q --no-deps --upgrade "torchao>=0.16.0"
pip install -q transformers==5.18.0 "gguf>=0.17.0"
pip install -q --no-deps trl==1.15.0
pip freeze > "$OUT/freeze.txt"
python - <<PY
import time; from huggingface_hub import snapshot_download
t=time.time(); snapshot_download("$MODEL"); print("download_s", round(time.time()-t))
PY
# torchvision: the model's image processor resizes pictures with it
python -c "import unsloth, torch, torchvision, PIL; print('unsloth', unsloth.__version__, 'torch', torch.__version__, 'torchvision', torchvision.__version__)" | tee -a "$OUT/gpu.csv"
