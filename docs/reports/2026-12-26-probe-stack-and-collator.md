# Post-mortem: the training loader for pictures could not have run on the rented machine (#100)

**Summary.** `train/run_lora.py` and `train/setup_vm.sh`, written for #100 and never run, held three faults that a paid probe would have met one after the other: the pinned transformers has no code for the model, the step with pictures called a processor that the machine does not load, and it gave the model no `mm_token_type_ids`. A fourth fault was in the data check: the local tokenizer is not the model's. All four were found on a PC without a GPU before any machine was rented, and the part of `run_lora.py` before the weights now runs there. The load of the weights through unsloth is still untested.

## Symptom

None: nothing had run. The faults were found by reading the files of `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` and the source of transformers 5.18.0 and 5.27.1, and by running the model's own code at a tiny size on a CPU.

## Root cause

1. **`setup_vm.sh` pinned `transformers==5.18.0`.** The repository's `config.json` says `model_type: qwen4_moe` and `transformers_version: 5.26.0.dev0`. transformers 5.18.0 holds `models/qwen4_exp` only; `models/qwen4_moe` is in 5.27.1. The pin came from Unsloth's GGUF notebook, which loads a text model of the `qwen4_exp` kind. Unsloth's notebook for these weights (`Qwen4_(35B_A3B)-Conversational_bnb_4bit.ipynb`) installs `transformers==5.27.0`, `trl==1.15.0` and unsloth and unsloth_zoo from the head of their GitHub repositories.
2. **The collator called `tok(input_ids=[...], images=...)`.** That is the call of `processing_qwen4.Qwen4VLProcessor`, the remote code that `processor_config.json` names in `auto_map`. Without `trust_remote_code` it is not loaded: transformers 5.27.1 maps `qwen4_moe` to its built-in `Qwen3VLProcessor`, which takes text and no ids, and unsloth 2026.12.16 falls back to the `tokenizer-compat/` tokenizer of the repository (`unsloth/models/vision.py:3317`, `:6822`).
3. **No `mm_token_type_ids`.** `Qwen4MoeModel` raises `ValueError` when `image_grid_thw` comes without them (`modeling_qwen4_moe.py:2284`). They mark the pads of a picture with 1, and the positions of the picture's tokens are computed from them.
4. **`data/interim/qwen4_tokenizer` is not the model's tokenizer.** Its `tokenizer.json` has 248,320 entries against the 248,077 of `tokenizer-compat/tokenizer.json`, and other merges. It splits 3 of the 6,590 texts of the v4 validation set otherwise, all at Thai words (` สัปดาห์` is one token for the model and three there). Where the folder came from is not recorded.

## Why it would have cost money

Each fault stops the run at a later point than the one before: the first at the load of the weights, after a download of 42 GiB; the second and third at the first step that holds a picture, after the load. With one fault found for each rented session, the probe would have been paid for three times before it measured anything. The fourth fault stops nothing: the hash of the first example is the same with both tokenizers, and the lengths differ by 72 tokens in 16.4 million.

## Fix

- `train/setup_vm.sh`: the installs of Unsloth's notebook for these weights, in its branch that keeps the machine's torch; an import of `Qwen4MoeForConditionalGeneration` and of torchvision before the download; the set is fetched before the weights when `DATA_REPO` and `HF_TOKEN` are given.
- `train/chat_mask.py`: `load_tokenizer(folder)` loads `tokenizer.json` and `chat_template.jinja` of `tokenizer-compat/`, and `check_dataset`, `03` and `run_lora.py` all use it. `picture_types(ids, pad, grids)` gives `mm_token_type_ids` and raises when the pads of a picture in the ids are not those its grid makes. `one_pad_each` is gone with the call that needed it.
- `train/run_lora.py`: the tokenizer and the image processor are loaded from the model's files and not taken from unsloth; a step with pictures holds the ids that `check_dataset` counted, the features and grids of the image processor and the type ids; the set is encoded, both hashes are matched and one batch with pictures is built before the weights are loaded.
- From an independent review of that change, which found no fault in the collator and six ways to lose a paid attempt: `setup_vm.sh` prints the `HF_HOME` to export, because the one it sets ends with the script and `run_lora.py` would fetch the 42 GiB again to the system disk; it stops at once on a Python older than 3.11 and on a token that cannot read the set; `run_lora.py` checks every picture file before the load, sees one card (`CUDA_VISIBLE_DEVICES`, as Unsloth's notebook sets it), and a `--max-steps` run with `--verify-export` also evaluates the shortest validation example and the longest with pictures (`eval_probe`), since evaluation ran only in the full run; `.gitattributes` keeps `*.sh` at LF.

## How it was found

By checking, one at a time, what the probe command needs from the machine: the class in `config.json` against the model folders of two transformers wheels; `auto_map` in the processor and tokenizer configurations against the loader of unsloth; the two `tokenizer.json` files field by field, then against `tiktoken.model` built with the `tiktoken` library; then the model class itself, built at a tiny size from the repository's `config.json`.

## Why it slipped through

The loader was written from the source of unsloth 2026.12.16 and the repository's `processing_qwen4.py` without a check of which processor a load without `trust_remote_code` returns, and the version pin was carried over from the notebook of another file format. No test can reach this code: it needs a GPU, and the suite runs without transformers.

## Validation

All on a PC, transformers 5.27.1, torch 2.14.0 and torchvision 0.29.2 on a CPU, with the tokenizer and configuration files of the model's repository:

- The red of the new tests was read: `picture_types` as a stub that marks nothing failed with `assert [0, 0, 0, ...] == [0, 0, 1, ...]` and three `DID NOT RAISE ValueError`. `python -m pytest tests/ -q`: 484 passed, 1 skipped.
- All 1,554 pictures of v4 through `AutoImageProcessor.from_pretrained` of the model: the pads of each equal `picture_pads`, 0 differ.
- 12 validation examples with pictures (the 6 with the fewest and the 6 with the most): `input_ids`, `mm_token_type_ids`, `pixel_values` and `image_grid_thw` of `Qwen3VLProcessor` on the rendered text equal the ids of `encode()`, the mask of the pads, and the output of the image processor alone.
- `Qwen4MoeForConditionalGeneration` built from the repository's `config.json` with small sizes: a batch with three pictures (8,695 tokens) and a text batch both give a loss of 12.42, which is `ln(248320)`; the same batch without the type ids raises the `ValueError` of point 3. Its modules of the seven adapter kinds are 10, 10, 10, 10, 30, 30, 30, all in `model.language_model`.
- `tokenizer-compat/` against `tiktoken.model`: 0 of 4,000 texts of the set differ, and the three Thai texts agree. `python -m train.check_dataset` with those files at 32,768 passes on v4: 13,525,125 and 2,888,965 tokens, hashes `fd44427d…` and `06aeed01…` as before.
- `train/run_lora.py` itself, with a stand-in for `unsloth` that stops at `FastVisionModel.from_pretrained`: the tokenizer and image processor load from the Hub, both `--expect` hashes match, 1,673 examples and 13,525,125 tokens are encoded, 3,119,980 of them taught with `--shell-head 384`, and `first_picture_batch` holds the five tensors.

- The whole of `train/run_lora.py` in probe mode (`--max-steps 2 --accumulate 2 --verify-export`) on a CPU, with a stand-in for `unsloth` that returns the tiny model and wraps it with PEFT 0.22.0 through the expression that `unsloth_zoo.peft_utils.get_peft_regex` builds, on 11 short examples of v4 (5 with pictures): 130 modules matched, all `nn.Linear`, `lora_modules` equal to `ADAPTER_MODULES`, two steps, `eval_probe` 12.43, `done`. The reviewer ran the full mode the same way: evaluation before, during and after, and two saved states.
- transformers 5.27.0 against 5.27.1: 17 files differ, none under `qwen*`, image processing, `processing_utils` or `training_args` (the reviewer's comparison of the two wheels).

Not validated: `setup_vm.sh` on any machine; `FastVisionModel.from_pretrained`, `get_peft_model`, a training step and the export on a GPU; the GGUF export of the adapter, which clones llama.cpp and runs its converter; unsloth from GitHub, of which only the release 2026.12.16 was read. Unsloth's notebook for these weights trains text with `FastLanguageModel`; `FastVisionModel` with pictures on this model is shown nowhere by Unsloth.

## Action items

- The probe of #100 (`--max-steps 2 --verify-export`) is the test of what is not validated. Owner: the agent, after the developer allows a machine.
- `unsloth install-kernels` reports nothing when it skips a kernel, so a slow `seconds_per_token` in the probe is the only sign of one that is missing.
- unsloth and unsloth_zoo come from the head of their repositories, so two installs can differ. `freeze.txt` records the commits; the full run uses the machine of the probe or those commits. Ledger, row of #100.
- Sets are built and checked with `data/interim/qwen4_tokenizer_compat` from now on, and whether the GGUF of evaluation splits Thai text as the model does is open. Ledger, untracked row.
