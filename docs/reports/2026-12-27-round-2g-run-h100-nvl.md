# Run record: Round 2g v4 trained for one epoch on an H100 NVL (#100)

**Summary.** `data/processed_r2g_v4` (1,673 training examples, 13,525,125 tokens, 3,119,980 of them taught) was trained for one epoch, 419 steps, on a rented H100 NVL on 2026-12-26 (UTC). The loss on the 81 validation examples went from 1.4523 to 1.0664. Training took 96 minutes, the pod ran 2 hours 17 minutes, and the account went from 19.57 to 12.40 USD. The adapter is merged into a copy of `UD-Q4_K_XL` on the PC with 99.4 to 100% of its change in the file. The merged model has not been loaded in Strata and not been evaluated: that is the next step.

The speed that the two-step probe of 2026-12-26 reported was a compile time and not a speed. The estimate built on it, 12.4 hours and 7.6 USD for an epoch on an A40, is withdrawn (below, and #106).

## The machine

RunPod, pod `minosft-r2g`, one H100 NVL (95,830 MiB), 18 vCPU, 141 GB of RAM by the deploy page, 3.21 USD an hour with a 50 GB container and an 80 GB volume. Image `runpod/pytorch:3.1.1-cu1320-torch280-ubuntu2404` (Python 3.12.3, torch 2.8.0+cu129, torchvision 0.23.0+cu129), transformers 5.27.0, unsloth at `99425313` and unsloth_zoo at `a361d3c7`: both newer than on the A40 four hours earlier (`b5447607`, `09854845`), because `setup_vm.sh` installs the head of both repositories.

- `setup_vm.sh` ended with exit 0 in about 9 minutes. The volume of this host is a network file system (`mfs#...` in `df`), and the 42 GiB of weights took 174 seconds, against 30 on the A40's host.
- The run read the weights from a copy in `/dev/shm` (66 GB). That copy was made on a wrong guess (below) and was kept; whether it changes anything was not measured.

## The probe

`run_lora.py --max-tokens 32768 --offload-layers 0 --max-steps 2 --verify-export` with both hashes: the hashes matched, `first_picture_batch` held the five tensors (32,718 ids, 1,024 patches), `lora_modules` was `ADAPTER_MODULES`, `frozen_outside_text` was empty, the losses of the two steps were 0.4875 and 1.4370 (0.4869 and 1.4396 on the A40), the evaluation of two examples gave 1.1024 in 13 seconds, the adapter was exported and the run ended with exit 0. On the card: 21.64 GiB after the load, 48.7 GiB at the peak of the first step, 73.38 GiB at the peak of the probe. unsloth did not run out of memory as on the A40; it reported that gradient checkpointing "keeps 2 of 40 decoder layers' activations instead of recomputing them".

`seconds_per_token` of this probe was 0.00278, against 0.00272 on the A40.

## The run

`run_lora.py --max-tokens 32768 --offload-layers 0 --epochs 1 --deadline-min 270` with both hashes, started 19:34 UTC, `RUN_EXIT=0` at 21:17 UTC. The deadline was not reached.

| | |
|---|---|
| steps | 419 of 419 (one example a step, 4 accumulated) |
| loss on 81 validation examples before | 1.4523 |
| at steps 50, 100, 150, 200, 250, 300, 350, 400 | 1.1676, 1.1160, 1.1003, 1.0835, 1.0754, 1.0711, 1.0652, 1.0662 |
| after | 1.0664 |
| one evaluation of the 81 examples | 94 to 98 seconds |
| `train_seconds` (holds the eight evaluations during training) | 5,757 |
| a step, steps 3 to 419 without the step after an evaluation | median 11 s, mean 11.3 s, longest 37 s |
| first step, second step | 127 s, 50 s |
| a token, from 13,525,125 tokens in about 5,000 s of training | 0.00037 s |
| peak on the card | 76.03 GiB of 93.6 |
| card utilization, `nvidia-smi` once a minute, 97 samples | mean 84.5%; 76% of the samples at 90% or more |
| memory-controller utilization of the same samples | mean 22.6%, highest 37% |

The mean training loss of each 50 steps was 1.312, 1.282, 1.206, 1.171, 1.190, 1.242, 1.185, 1.263 and, for the last 19 steps, 1.094. The steps are not comparable one with another (the order is weighted by length), so the validation loss is the reading. It stopped falling at about step 350.

Two readings that the card choice had asked for and that were guessed before: the card was busy for most of each step once compilation was over, and its memory controller was at a quarter. That fits a run bound by compute and not by memory bandwidth on this card. It is one card and one sample a minute.

## The adapter and the merge

The exported `Qwen4-35B-A3B-lora-f16.gguf` (40.3 MB) holds 100 pairs for the 130 trained modules: `attn_qkv_gate` has rank 32 and carries `in_proj_qkv` and `in_proj_z` together. Checked on the probe's adapter, layer 0: with the scale `alpha / rank` that `merge_lora_gguf.py` applies (16/32 for that tensor, 16/16 for `ssm_out`), the five largest singular values of the GGUF product equal those of the safetensors adapter (8.494, 6.125, 5.475, 5.177, 5.073 for `attn_qkv_gate`; 5.865 against 5.864 for `ssm_out`). The elements are not in the same order as in the safetensors file, so this shows the sizes and not the layout; the layout is unsloth's.

`python -m train.merge_lora_gguf` on the PC, 69 seconds: all 100 tensors exist in `UD-Q4_K_XL-00001-of-00002.gguf` and are Q8_0. By kind of tensor, the median of `change_vs_weight` is 0.0028 to 0.0045 and of `change_kept` 0.998 to 1.0005 (lowest of any tensor 0.994); `noise_on_adapter_inputs` is 0.10 to 0.21. The merged file and the stand-in for its second shard are in the model folder of the PC under the names that the earlier serve script expects. The files of the Round 1 merge that had those names were deleted on 2026-12-27 at the developer's request; the Round 1 adapters themselves are still on the PC.

Kept on the PC, outside Git (`data/runs/r2g_v4_h100nvl/`): `report.json`, the adapter in both forms, the two newest saved states, the logs, the step times and `merge_report.json`.

## What went wrong

1. **The probe's speed was a compile time.** `run_lora.py` computes `seconds_per_token` from the steps after the first, and with `--max-steps 2` that is the second step, which still compiles: the card stood at 0% in all nine 15-second samples of that step, and two cards that differ several times in compute gave 0.00272 and 0.00278. The full run was 7.5 times faster than its probe said. The record of 2026-12-26 turned that number into "10.2 hours an epoch, 12.4 hours and 7.6 USD on the A40", the developer was told so, the cards were compared against it with published ratios, and credit was added for a faster card. The speed of the A40 has never been measured, so whether it would have been cheaper is not known. Tracked as #106.
2. **Two probes were killed on a guess.** The card was idle in the first step. The network volume was guessed to be the cause; the weights were copied to `/dev/shm` and the probe was stopped twice. A stack taken with `faulthandler` then showed `torch/_dynamo/convert_frame.py` under `unsloth/models/_block_compile.py`: compilation, which the A40's own `first_step_min` and a comment in `run_lora.py` already recorded. Cost: about 8 minutes of the pod.
3. **`pkill -f` over SSH killed its own shell**, because the SSH command line held the pattern, and the rest of that command did not run.

The rules drawn from these are in `Obsidian-MinosFT/feedback/paid-gpu-run-rules.md`.

## Not validated

- The merged model has not been loaded in Strata, and no answer of it has been read. The eight criteria of the evaluation against the base have not been run.
- Whether the GGUF adapter's layout matches the base file is taken from unsloth's export; only sizes were checked here.
- Two epochs, another learning rate, and any card other than this one for a full run.
- `runpodctl get pod` answered "Unauthorized" with the pod's own key; `runpodctl stop pod` worked with it, and the console showed both pods stopped afterwards.

## Action items

- Load the merged model in Strata and run the evaluation against the base (ledger, row of the Round 2g run).
- #106: `seconds_per_token` and `--fit` must not read a compile step.
- Done 2026-12-27: the pods `minosft-r2g` and `minosft-probe` and their volumes were deleted at the developer's request; the account showed 12.19 USD. #100 was closed with the developer's agreement.
- Done 2026-12-27: the merged model loaded in Strata on the PC and answered two short questions. That is a load check and no evaluation.
