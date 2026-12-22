#!/usr/bin/env bash
# Install the training stack on a Colab VM and download the GGUF (#12). Versions follow Unsloth's Qwen4 Q4 notebook.
set -euo pipefail
OUT=${OUT:-/content/setup_out}; QUANT=${QUANT:-UD-Q4_K_XL}
mkdir -p "$OUT"
nvidia-smi --query-gpu=name,memory.total --format=csv | tee "$OUT/gpu.csv"; free -g; df -h /content
pip install -q sentencepiece protobuf "datasets>=4.7.0,<5.0.0" "huggingface_hub>=0.34.0" hf_transfer tiktoken
pip install -q --no-deps bitsandbytes accelerate peft triton "unsloth>=2026.12.4" "unsloth_zoo>=2026.12.3"
unsloth install-kernels || echo "install-kernels failed: $?"
pip install -q --no-deps --upgrade "torchao>=0.16.0"
pip install -q transformers==5.18.0 "gguf>=0.17.0"
pip install -q --no-deps trl==1.15.0
pip freeze > "$OUT/freeze.txt"
python - <<PY
import time; from huggingface_hub import snapshot_download
t=time.time(); snapshot_download("unsloth/Qwen4-35B-A3B-GGUF", allow_patterns=["$QUANT/*"]); print("download_s", round(time.time()-t))
PY
python -c "import unsloth, torch; print('unsloth', unsloth.__version__, 'torch', torch.__version__)" | tee -a "$OUT/gpu.csv"
