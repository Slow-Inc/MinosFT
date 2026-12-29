#!/usr/bin/env bash
# Install the training stack on a rented GPU machine, fetch the dataset and download the 4-bit weights with their vision tower (#12, #100).
# The installs are those of Unsloth's notebook for these weights (`Qwen4_(35B_A3B)-Conversational_bnb_4bit.ipynb`, read 2026-12-26),
# its branch that keeps the machine's own torch and torchvision. transformers before 5.26 has no `qwen4_moe` model.
# WORK is where the machine keeps large files: /workspace on RunPod, /content on Colab.
# With DATA_REPO (the private dataset repository) and HF_TOKEN (a read-only token for it) set, the set is fetched to $WORK/data.
# DATA_SUBDIR is the folder of the set in that repository (v4, v5, ...): it has no default, so that no run trains on another set by mistake.
set -euo pipefail
WORK=${WORK:-/workspace}; OUT=${OUT:-$WORK/setup_out}; MODEL=${MODEL:-unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit}
export HF_HOME=${HF_HOME:-$WORK/hf}  # 42 GiB of weights: not on the small system disk
# An SSH shell has none of the container's variables, and pip refuses the system Python of Ubuntu 24.04 without this one.
export PIP_BREAK_SYSTEM_PACKAGES=1
mkdir -p "$OUT"
python -c "import sys; assert sys.version_info >= (3, 11), 'transformers 5.27 needs Python 3.11 or newer: ' + sys.version"
if [ -n "${DATA_REPO:-}" ]; then  # in the first second: a token that cannot read the set must not cost an install and a download
  curl -sf -o /dev/null -H "Authorization: Bearer ${HF_TOKEN:?DATA_REPO is set and HF_TOKEN is not}" "https://huggingface.co/api/datasets/$DATA_REPO" \
    || { echo "HF_TOKEN cannot read the dataset repository named by DATA_REPO"; exit 1; }
  : "${DATA_SUBDIR:?DATA_REPO is set and DATA_SUBDIR (the folder of the set in it, such as v5) is not}"
fi
nvidia-smi --query-gpu=name,memory.total --format=csv | tee "$OUT/gpu.csv"; free -g; df -h "$WORK"
# cut_cross_entropy, einops, msgspec, psutil: required by unsloth_zoo, which is installed without its dependencies
pip install -q sentencepiece protobuf "datasets>=4.7.0,<5.0.0" "huggingface_hub>=0.34.0" hf_transfer tiktoken pillow cut_cross_entropy einops msgspec psutil
pip install -q --no-deps unsloth_zoo bitsandbytes accelerate peft trl triton unsloth
unsloth install-kernels || echo "install-kernels failed: $?"
pip install -q --no-deps --upgrade "torchao>=0.16.0"
pip install -q transformers==5.27.0 "gguf>=0.17.0"
pip install -q --no-deps trl==1.15.0
pip install -q --no-deps --force-reinstall "unsloth @ git+https://github.com/unslothai/unsloth" "unsloth_zoo @ git+https://github.com/unslothai/unsloth-zoo"
pip freeze > "$OUT/freeze.txt"  # the commits of unsloth and unsloth_zoo are in it
# Before the large download: a stack that cannot build the model or resize a picture (torchvision) stops here.
python -c "import unsloth, torch, torchvision, PIL, transformers; from transformers import Qwen4MoeForConditionalGeneration
print('unsloth', unsloth.__version__, 'transformers', transformers.__version__, 'torch', torch.__version__, 'torchvision', torchvision.__version__)" | tee -a "$OUT/gpu.csv"
python - <<PY
import os, time; from huggingface_hub import snapshot_download
if os.environ.get("DATA_REPO"):
    sub = os.environ["DATA_SUBDIR"]
    snapshot_download(os.environ["DATA_REPO"], repo_type="dataset", allow_patterns=f"{sub}/*", local_dir="$WORK/data")
    missing = [f for f in ("train.jsonl", "val.jsonl") if not os.path.isfile(os.path.join("$WORK/data", sub, f))]
    assert not missing, f"{sub}/ in the dataset repository has no {missing}: stopped before the 42 GiB of weights"
t=time.time(); snapshot_download("$MODEL"); print("download_s", round(time.time()-t))
PY
# The export of the adapter installs gguf with pip, so the run needs the second variable too.
echo "Before train/run_lora.py, in the shell that runs it:  export HF_HOME=$HF_HOME PIP_BREAK_SYSTEM_PACKAGES=1"
