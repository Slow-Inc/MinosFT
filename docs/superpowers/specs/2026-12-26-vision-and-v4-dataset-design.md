# Unified Vision + Tool-First Round 2g v4 Dataset & VLM QLoRA Design (2026-12-26)

> **Policy context (2026-12-29):** current Adaptive Thinking Tier/benchmark/Taste-SWE policy is [Adaptive Thinking Tier Policy](../../research/adaptive-thinking-tier-policy.md) (task-demand T0–T3 per turn, effort as ceiling, benchmark logs as training data for weak areas, separate `swe_behavior`/`taste_frontend_3d` primary quotas, new external held-out eval). Measurements/findings below remain historical evidence where they predate this policy.


> Tracking PRD: #97 · Component issues: #98 (`02` redaction & images), #99 (`03` filtering, vision & Deepseek Harness alignment), #100 (`train/` & `eval/` VLM QLoRA), integrating #95, #96, #77, #38, and #92.

## 1. Intent & Constraints

- **Single paid training run:** Combine multimodal visual critique (`Screenshot -> Critique -> Edit`) with all text/tool behavioral fixes into one final dataset (`data/processed_r2g_v4`) and one QLoRA run on RunPod.
- **Keep `<think>` intact (no flat character cap):** Preserve progressive architectural thinking while withholding (`context_only`) turns where `> 20,000` thinking characters lead to `< 2,000` action characters (`bloated_plan`).
- **Claude-only thinking (#86):** Only `claude-*` models teach `<think>`; Gemini 4 remains prose-only `language` / `trivial` data.
- **Privacy & security:** Never commit `data/`, `*.jsonl`, raw images, or private identifiers/repository handles to Git.

## 2. Approaches Considered

1. **Approach A (Selected) — `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` (`FastVisionModel`, 42.24 GiB, FP8 Engram) + Frozen Vision Tower + Sliding-Window Image Pruning (`<= 1024px`, `keep_images: 3`):**
   - Preserves full 32,768-token multi-step `Write -> Screenshot -> Critique -> Edit -> Verify` windows while keeping per-example vision tokens bounded (`<= ~2,700` tokens), freezes `model.visual` + `merger` so `mmproj-BF16.gguf` needs no change at serving time, trains the 7 language attention/GDN modules against an 8-bit FP8 Engram table (#92), and exports a `llama.cpp` f16 GGUF LoRA merged into `UD-Q4_K_XL` via `train/merge_lora_gguf.py`.
2. **Approach B (Rejected) — Short standalone 8K vision clips alongside 32K text examples:**
   - Breaks the surrounding file context needed for post-image `Edit` calls (triggering `blind_edit`).
3. **Approach C (Ruled out) — Packed GGUF (`gguf_packed=True`) or 110 GB BF16 full weights:**
   - Packed GGUF constructs `Qwen4ExpForCausalLM` (`qwen4_exp_text`) with no `mmproj` loader; 110 GB BF16 requires 2.6x more storage/VRAM with no accuracy gain over `unsloth-bnb-4bit`.

## 3. Architecture & Pipeline Changes

### 3.1 `scripts/02_redact_normalize.py` & `configs/filter_rules.yaml` (#98)
- **Redaction:** Match Git-Bash / MSYS paths (`/[a-zA-Z]/Users/<user>/...` -> `<WORKSPACE>/...`, `/[a-zA-Z]/Github/...` -> `<REPO>/...`), mask `26.\d+\.\d+\.\d+` virtual-LAN IPs to `10.0.0.1`, and share one `_ESCAPED` prefix constant with `03`.
- **Project exclusion:** Skip meta/home-root logs matching `safety.excluded_project_patterns` (`*MinosFT*`, `C--Users-*`).
- **Cross-language leak guard:** Flag Vietnamese Latin-extended diacritics (`[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0\u1EA0-\u1EF9]`) inside Thai prose unless present in the user prompt.
- **Image extraction:** When `--images-dir` is supplied, decode base64 PNG/JPEG blocks in `tool_result` and `user` records, downscale long edges above `--max-image-edge` (`1024`), write content-addressed `<sha256>.jpg` / `<sha256>.png` files, and attach `"images": [{"path": "<sha256>.jpg", "width": W, "height": H}]` on the emitted message.

### 3.2 `scripts/03_filter_rebalance.py` (#99, #95, #96, #77, #38)
- **Text & redaction fixes:**
  - `#95`: Exclude `[Image: original ...]` harness notices from `full` request anchors and example starts.
  - `#96`: Extend `_cut_around()` to preserve lines containing distinctive tokens referenced by the immediately following assistant turn; mark any turn that still references removed middle tokens (or an unexpectedly cleared immediate result) as `truncated_context` (`context_only`); prevent `history()` from clearing the tool result immediately preceding the first taught turn.
  - `#77`: Refuse session records from disabled sources or denylisted models even when passed directly as file inputs.
  - `#38`: Expand `FAILURE_RE` to catch harness denials (`blocked Page.navigate`, `not supported`, `INVALID_ARGS`, `invalid arguments`, `Internal Error`, `apply_patch verification failed`).
  - `blind_edit` recovery: Preserve `±3` lines around window-local `needed` `old_string`s when `_shortened()` trims earlier `Write`/shell arguments in `history()`, and pass window-local `needed` edits to `_cut_around()`.
  - Wider `CLAUDE_TEMP_PATH_RE` covering `Temp/claude/<hex>/<uuid>` without `/tasks`; record `code_commit` and `code_dirty` in `manifest.json`.
- **Multimodal turns:**
  - Render `tool` / `user` messages with attached images as Qwen4 content lists (`[{"type": "text", "text": ...}, {"type": "image", "image": rel_path, "width": W, "height": H}]`), omitting the redundant `[Image: original ...]` user notice when the preceding tool result carries the real image.
  - Count `ceil(W / 32) * ceil(H / 32) + 2` tokens per attached image inside `max_tokens` (`32,768`).
  - Keep at most `examples.keep_images` (`3`) latest images in an example (replacing older images in history with `[Earlier image cleared]`).
  - Trigger `blind_picture` **only** when an image read/notice has no attached image file.
- **Behavioral rebalancing & Deepseek Harness alignment:**
  - Reserve 1 slot under `max_examples_per_session` for a session's opening window (`Window #0`), subtracting `<skill>` / `<system-reminder>` text from the `min_taught_chars_per_token` denominator, and cap each tool call's argument contribution to the density numerator at `1,500` chars so 30KB `Bash` heredocs do not crowd out `Read -> Edit -> Verify` windows.
  - Mark turns with `> 20,000` thinking chars and `< 2,000` action chars as `bloated_plan` (`context_only`), and mark tool-less final replies immediately after an unresolved error result as `unresolved_error_stop`.
  - Deterministically convert 50% of compatible Claude sessions to Deepseek Harness tool names (`write`, `edit`, `read`, `read_image`, `grep`, `glob`, `pwsh`, `skill`) with concise parameter `description`/`required` schemas, strict JSON `bool` values, and a compact `<system-reminder>` context block on opening windows (attaching concise Claude tool descriptions on the remaining 50%).
  - Extract standalone `<think> + prose` turns of Opus 5.6 / Fable 5.2 with declared `tools` into high-effort non-tool `reasoning` examples so the model learns when *not* to call tools under `effort != "off"`.
  - Assign 4-gear `reasoning_effort`: `off` (no thinking), `low` (routine short-thought turns `< 250` max thinking chars, 15% cap of thinking examples), `xhigh` (deep architectural/3D planning `> 4,000` thinking chars from Opus 5.6 / Fable 5.2), and `high` (default primary gear).

### 3.3 `train/` & `eval/` (#100, #92)
- `train/chat_mask.py`: Support `Qwen4VLProcessor` multimodal encoding and offline vision-pad expansion (`ceil(W/32)*ceil(H/32)`), assert all vision tokens are `IGNORE (-100)`, and add `--shell-head` (`384`) so `focus()` masks the middle of oversized `Bash`/`PowerShell`/`pwsh` commands while keeping 100% of `Write`/`write` and `Edit`/`edit` code tokens.
- `train/run_lora.py` & `train/setup_vm.sh`: Load `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` via `FastVisionModel` (`finetune_vision_layers=False`), log `engram_dtype`, `vision_frozen`, `vram_after_load_gb`, and `host_ram_gb` to `report.json`, collate mixed text-only + image batches, support `--verify-export` during probes, and remove hardcoded `/content` paths.
- `train/check_dataset.py` & `eval/judge.py`: Validate 32,768-token budget including vision pads, verify image file existence, and detect Vietnamese-in-Thai leakage in evaluation.

## 4. As built for #98 and #99 (2026-12-26): where the code differs from section 3, and the measurement behind each difference

Section 3 is the design as it was approved. Each line below names what the code does instead, and the number that decided it. The numbers are from `data/processed_r2g_v3_1`, its pool, and the normalized logs of 2026-12-26.

### 4.1 `scripts/02_redact_normalize.py` (#98)

- **Pictures only from a file tool, never from the user role.** Redaction reads text and cannot see what a picture shows. The eight pictures that the user pasted showed real account names, the names and e-mail addresses of other people, and a home folder in a browser's address bar. The 230 screenshots of the real browser came from five sessions that also opened signed-in dashboards. `safety.image_tools` (`["Read"]`) names the tools whose pictures are extracted: a picture file that the session itself read, which is what the agent rendered (3,236 of 3,474 pictures). Every other picture is dropped as before. The pictures of a set must still be looked at before the set leaves the machine.
- **Always JPEG.** A picture with transparency is laid over white; no `.png` is written.
- **A file that exists decides its own size.** A later run with another `--max-image-edge` finds the file of the first run, and reports the width and height of that file.
- **Every path of a list of paths is masked.** A path joined to the one before it by `;`, `:`, `#` or `,` (`PYTHONPATH=a;b`, a `PATH` of home folders, `sed 's#a#b#'`) was written out again unmasked as the tail of the first match, and a path with separators escaped for sed (`D:\/Github\/...`) was not matched at all: 25 repository paths were left in the first normalized file of this branch, none in the last.
- **The exclusion covers the Claude logs only.** An Antigravity log has no project folder in its path. 24 of its 214 records were recorded in this repository; Antigravity gives 101 of the 1,910 examples of a trial build, all prose answers to general questions.
- **No shared escape constant with `03`.** `03` holds no second copy of it, so there is nothing to share.
- **Vietnamese in Thai in `eval/`:** `eval/harness_eval.py` already counts it (`thai_latin_ext`); nothing was added.

### 4.2 `scripts/03_filter_rebalance.py` (#99)

- **A picture is a side key, not a content block.** A tool message keeps its text in `content` and carries `images: [{"path", "width", "height"}]`. The functions of `03` and `assemble()` read `content` as text throughout; the trainer puts the picture after the text (#100). Until it can, `train/chat_mask.py::encode()` refuses an example that holds `images`, so that no run teaches a turn to describe a picture it was not shown.
- **`keep_images: 6`, not 3.** Of the 1,381 turns that answer pictures, 78% answer at most three at once and 95% at most six. With six, the sessions with pictures teach 200 more of those turns in 3% fewer tokens, because fewer examples start again from the middle of a task. All pictures that the first taught turn of an example answers are kept; an example ends before a picture that would push one of them out.
- **The call limit of 1,500 characters is for the order within a session only, and for shell tools only.** Used for `min_taught_chars_per_token` as designed, it left out 103 of 585 thinking examples and added no `Edit`. A `Write` is the work itself and counts in full.
- **The opening example is kept without changing how its size is counted.** None of the eleven opening examples under the floor held a skill text; their size is context of turns that are not taught. The reservation adds five opening examples.
- **`unresolved_error_stop` is not built.** With the wider `FAILURE_RE` of #38, no taught turn of v3.1 ends the work right after a failed result, and the rule would have held back honest reports of a failure or a refusal, which two existing tests require to stay taught.
- **No conversion to Deepseek Harness tool names.** 456 of the 477 Claude tool-use examples of v3.1 call `Bash`, and Deepseek Harness on Windows has no POSIX shell tool, only `pwsh`. Renaming a `Bash` call would teach POSIX commands in a PowerShell tool. Eleven examples (53 taught turns) call only tools that have an equivalent. The same holds for string booleans: the only ones in the logs are `Agent.run_in_background`, a tool that Deepseek Harness does not have.
- **No separate extraction of answers without tools.** A follow-up question inside a session is already taught with the tools declared, in the example of the task around it; the final answer of every task is one more such turn.
- **`effort_gears` as designed, without the 15% limit on `low`.** v3.1 splits into 205 `xhigh`, 342 `high` and 49 `low` (8%) of 596 thinking examples, so the limit would not bind. The manifest reports `effort`, and the limit is to be added if a build exceeds it.
- **A picture costs what the model's processor makes of it, not `ceil(W/32) * ceil(H/32)`.** The processor (`Qwen2VLImageProcessorFast`, patch 16, merge 2, at least 65,536 pixels) takes each side to the nearest multiple of 32 and enlarges a small picture first. Over the 3,425 pictures of 2026-12-26 the design's rule counted 1.6% too many tokens, and up to 63 too few for each of the ten pictures under 65,536 pixels, which could put an example over 32,768 on the rented machine. `03` asks `train/chat_mask.py::picture_pads()`.
- **A file read again after the same turn wrote it anew is not a repeated call.** With the pictures shown, 42 turns of Opus 5.6 and Fable 5.2 that take a screenshot again and read the same file were held back as `repeated_call`; 2 are left.
- **`code_dirty` looks at `scripts/`, `configs/` and `train/`**, so a changed note of the memory vault does not mark a set.
- **#96, beyond the design:** a turn that writes a path, a code identifier or a number found only in the removed middle of the result it answers is not taught (`truncated_context`), and the lines it uses stay in the cut result where they fit, with as much room as the ends have. An ordinary long word is no such name.

### 4.3 `train/` (#100)

- **Done and tested here:** `picture_pads()`; `encode()` gives the template each picture as a block after the text of its message and replaces the one `<|image_pad|>` by the picture's pads; `focus(shell_head=...)` cuts only the calls of shell tools; `check_dataset` uses `--shell-head` 384, refuses a taught picture token, and with `--images DIR` refuses a picture that is no file of the recorded size. Run with the real tokenizer on a trial build's validation file: 239 examples, 244 pictures, 152,655 picture tokens, none over 32,768.
- **Run on a rented A40 (2026-12-26):** `train/setup_vm.sh`, which installs what Unsloth's notebook for these weights installs (transformers 5.27.0; unsloth and unsloth_zoo from GitHub), and `train/run_lora.py --max-steps 2 --verify-export` at 32,768 tokens with pictures: load, adapter, two steps, evaluation and the GGUF export of the adapter. With `--offload-layers 0` the peak is 43.81 GiB and a token takes 0.00272 s; with unsloth's own plan ("auto", the default) 26.7 GiB and 0.00417 s. Numbers and what is not explained: `docs/reports/2026-12-26-probe-stack-and-collator.md`. The two times are of a step that still compiles and are no speeds (#106).
- **Full run on a rented H100 NVL (2026-12-26):** one epoch, 419 steps, validation loss 1.4523 to 1.0664, 96 minutes of training at 0.00037 s a token, peak 76.03 GiB: `docs/reports/2026-12-27-round-2g-run-h100-nvl.md`.
- **Run on a PC with transformers 5.27.1 (2026-12-26):** everything of `run_lora.py` before the weights. It loads the tokenizer from the `tokenizer-compat/` files of the model's repository (`chat_mask.load_tokenizer`, also used by `check_dataset` and `03`) and the model's image processor, and does not take them from unsloth. A step with pictures gives the model the ids that `check_dataset` counted, the features and grids of the image processor, and `mm_token_type_ids` (`chat_mask.picture_types`), and stops when a picture's pads are not those of its grid. This replaced a collator written for the repository's own `processing_qwen4.py`, which transformers does not load without `trust_remote_code` and whose call the built-in processor does not take. Record: `docs/reports/2026-12-26-probe-stack-and-collator.md`.
- **Read from the public weight index and shard headers of the 4-bit repository (2026-12-26):** the text model is `model.language_model` with 130 modules of the seven adapter kinds; the multi-token head `mtp` has four modules of the same names; transformers 5.27 drops `mtp.*` when it loads the model, and `run_lora.py` freezes and reports an adapter outside `model.language_model` should a loader keep the head; the vision tower `model.visual` has none of the names; the n-gram table is `...ngram_embedding.shard_N.weight`, stored as `F8_E4M3`, 19.4 GiB of the 42.25. Whether an 8-bit float table is what #92 means by Q8_0 is the developer's call.
- **The table stays in host RAM.** The model lists it in `_no_placement_params` and looks its rows up on the table's own device (`modeling_qwen4_exp.py`, transformers 5.18.0), and unsloth keeps such a tensor off the device map on a single card (`loader_utils.exclude_no_placement_params`). Measured on the card: 21.64 GiB after the load with every layer on it, so the table is not there; unsloth reads it as a frozen table from the weight files, and `ngram_table` of `report.json` finds no tensor of that name.
- **Not known:** whether the peak of 43.81 GiB returns later in a full run, and why the evaluation loss of the probe differs between the two offload modes.
- **`eval/`:** nothing changed. `eval/harness_eval.py` already counts Vietnamese letters in a Thai answer.
