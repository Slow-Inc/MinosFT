"""Train the MinosFT LoRA on the 4-bit weights with their vision tower, which stays frozen (#12, #100). Runs on a rented GPU; needs bf16.

    python -u run_lora.py --data $WORK/train.jsonl --val $WORK/val.jsonl --images $WORK/images --out $WORK/train_out --epochs 2 --max-tokens 32768

`--max-tokens` defaults to 16384 and every example must fit: `data/processed_r2g_v4` is built for 32768.
An example may hold pictures (`images` on a message, files in `--images`). The model's image processor makes the picture
features; the pads they fill must be those that `check_dataset` counted, or the step fails. The tokenizer is the one of
`check_dataset`: the `tokenizer-compat/` files of the model's repository.

The examples are encoded and checked before the weights are loaded, so that a fault in the data costs no load.
HF_HOME must be the one that `setup_vm.sh` downloaded to (it prints the line to export), or the weights are fetched again.

The first steps are the longest examples: run once with --max-steps 2 --verify-export and its own --out, and a run that cannot fit, evaluate or export fails there. The adapter is saved every
`--save-every` steps, and `--resume` continues from the newest saved state. report.json holds every measurement.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # one example a step, and `offload_layers` streams on one card
from unsloth import FastVisionModel  # must be imported before transformers
import torch
from huggingface_hub import snapshot_download
from PIL import Image
from transformers import AutoImageProcessor, Trainer, TrainerCallback, TrainingArguments
from transformers.trainer_utils import get_last_checkpoint

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chat_mask import ADAPTER_MODULES, IGNORE, adapters, encode, epochs_that_fit, load_tokenizer, offload_layers, picture_faults, picture_types  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--data", type=Path, required=True)
ap.add_argument("--val", type=Path, required=True)
ap.add_argument("--out", type=Path, required=True)
ap.add_argument("--images", type=Path, help="the folder of the pictures that the examples name")
ap.add_argument("--model", default="unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit")
ap.add_argument("--max-tokens", type=int, default=16384)
ap.add_argument("--epochs", type=float, default=2)
ap.add_argument("--fit", type=Path, help="report.json of a --max-steps run; lowers --epochs to what fits in --train-min")
ap.add_argument("--train-min", type=float, default=110)
ap.add_argument("--lr", type=float, default=1e-4)
ap.add_argument("--rank", type=int, default=16)
ap.add_argument("--accumulate", type=int, default=4)
ap.add_argument("--save-every", type=int, default=25)
ap.add_argument("--max-steps", type=int, default=-1, help="for a speed and memory probe")
ap.add_argument("--deadline-min", type=float, default=1e9, help="stop and export before this many minutes")
ap.add_argument("--expect-ids", help="sha256 printed by check_dataset for the first training example")
ap.add_argument("--expect-picture-ids", help="sha256 printed by check_dataset for the first training example with a picture")
ap.add_argument("--label-head", type=int, help="teach only this many tokens at the start of a long turn, and its last 16")
ap.add_argument("--shell-head", type=int, default=384, help="that limit for the calls of shell tools only; a Write or an Edit is taught whole")
ap.add_argument("--verify-export", action="store_true", help="export the adapter after a --max-steps run too, so that a failure costs minutes")
ap.add_argument("--context-thinking", nargs="*", default=[], help="sources whose thinking is context and is not taught")
ap.add_argument("--offload-layers", type=offload_layers, default="auto",
                help="decoder layers kept in host RAM and swapped onto the card; 0 on a 48 GB card (2.7 ms a token, against 4.2 with auto)")
ap.add_argument("--resume", action="store_true")
args = ap.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
report: dict = {"args": {k: str(v) for k, v in vars(args).items()}, "gpu": torch.cuda.get_device_name(0)}
T0 = time.time()


def save(**new) -> None:
    report.update(new, minutes=round((time.time() - T0) / 60, 1))
    (args.out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("REPORT", json.dumps(new, ensure_ascii=False)[:600], flush=True)


# The tokenizer and the image processor are loaded from the model's files here and not taken from the loader of the
# weights, so that the ids are those of `check_dataset` by construction. Run on transformers 5.27.1, their output is
# that of transformers' own processor for the model: ids, type ids, picture features and grids.
text_tok = load_tokenizer(Path(snapshot_download(args.model, allow_patterns=["tokenizer-compat/*"])) / "tokenizer-compat")
image_processor = AutoImageProcessor.from_pretrained(args.model)
PAD = text_tok.convert_tokens_to_ids("<|image_pad|>")


def rows(path: Path, context_thinking: list[str] | None) -> list[dict]:
    """None: no thinking is taught, whatever the source. That makes the validation loss the same measure in every run."""
    out = []
    for e in map(json.loads, path.open(encoding="utf-8")):
        r = encode(e, text_tok, args.label_head, context_thinking is not None and e["metadata"]["source"] not in context_thinking, args.shell_head)
        assert not args.images or not picture_faults(e, args.images), picture_faults(e, args.images)
        out.append(r | {"pictures": [p["path"] for m in e["messages"] for p in m.get("images") or ()]})
    assert all(len(r["input_ids"]) <= args.max_tokens and any(x != IGNORE for x in r["labels"]) for r in out)
    assert args.images or not any(r["pictures"] for r in out), "the examples name pictures: give their folder as --images"
    return out


def collate(batch: list[dict]) -> dict:
    """One example a step. Its pictures are read here, so that only those of the step are in memory."""
    [r] = batch
    if not r["pictures"]:
        return {k: torch.tensor([r[k]]) for k in ("input_ids", "labels")}
    features = image_processor(images=[Image.open(args.images / p).convert("RGB") for p in r["pictures"]], return_tensors="pt")
    types = picture_types(r["input_ids"], PAD, features["image_grid_thw"].tolist())
    return dict(features) | {"input_ids": torch.tensor([r["input_ids"]]), "labels": torch.tensor([r["labels"]]), "mm_token_type_ids": torch.tensor([types])}


# The files of the model's repository could be another revision than the one the dataset was checked with.
def first_ids(with_picture: bool) -> str:
    lines = map(json.loads, args.data.open(encoding="utf-8"))
    e = next(e for e in lines if not with_picture or any(m.get("images") for m in e["messages"]))
    return hashlib.sha256(json.dumps(encode(e, text_tok)["input_ids"]).encode()).hexdigest()


for expected, with_picture in ((args.expect_ids, False), (args.expect_picture_ids, True)):
    if expected:
        assert first_ids(with_picture) == expected, f"token ids differ from the local check: {first_ids(with_picture)}"


def weighted(data: list[dict]) -> list[dict]:
    random.Random(3407).shuffle(data)
    longest = sorted(data, key=lambda r: -len(r["input_ids"]))[: args.accumulate]
    return longest + [r for r in data if not any(r is x for x in longest)]


train, val = weighted(rows(args.data, args.context_thinking)), sorted(rows(args.val, None), key=lambda r: len(r["input_ids"]))[::3]
with_pictures = next((r for r in train if r["pictures"]), None)
save(examples=len(train), tokens=sum(len(r["input_ids"]) for r in train),
     trained_tokens=sum(x != IGNORE for r in train for x in r["labels"]), val_examples=len(val),
     first_picture_batch=with_pictures and {k: list(v.shape) for k, v in collate([with_pictures]).items()})

assert torch.cuda.is_bf16_supported(including_emulation=False), "fp16 skipped every step at 1,024 tokens on the T4"
model, tok = FastVisionModel.from_pretrained(model_name=args.model, load_in_4bit=True, offload_layers=args.offload_layers, max_seq_length=args.max_tokens)
model = FastVisionModel.get_peft_model(
    model, r=args.rank, lora_alpha=args.rank, lora_dropout=0, bias="none", random_state=3407, target_modules=list(ADAPTER_MODULES),
    finetune_vision_layers=False, finetune_language_layers=True, finetune_attention_modules=True, finetune_mlp_modules=True,
    use_gradient_checkpointing="unsloth",
)
FastVisionModel.for_training(model)
# What the adapter is on, read from the model and not taken from the arguments. Only the text model is trained, as with
# the GGUF loader: the vision tower is served from its own file, and the multi-token head (`mtp`) has modules named as
# those of the text model. An adapter that landed outside the text model is frozen at its zero start and reported.
kinds, outside = adapters([n for n, p in model.named_parameters() if p.requires_grad])
for n, p in model.named_parameters():
    if n in outside:
        p.requires_grad_(False)
# The n-gram table belongs in host RAM: the model lists it in `_no_placement_params` and looks its rows up where it is,
# and unsloth keeps such a tensor off the device map (`loader_utils.exclude_no_placement_params`). Read here, not assumed.
table = Counter(f"{t.dtype} on {t.device.type}" for n, t in [*model.named_parameters(), *model.named_buffers()] if "ngram_embedding" in n)
save(vram_after_load_gb=round(torch.cuda.memory_allocated() / 2**30, 2), lora_modules=kinds, frozen_outside_text=outside[:8], frozen_outside_text_count=len(outside),
     ngram_table=dict(table) or "no tensor is named ngram_embedding",
     host_ram_gb=round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1))
assert kinds == ADAPTER_MODULES, f"adapters by kind of module: {kinds}, wanted {ADAPTER_MODULES}"


if args.fit:
    speed = json.loads(args.fit.read_text(encoding="utf-8"))["seconds_per_token"]
    args.epochs = epochs_that_fit(args.train_min, speed, report["tokens"], args.epochs)
    save(epochs=args.epochs, fit_seconds_per_token=speed)
step_ends: list[float] = []


class Watch(TrainerCallback):
    def on_step_end(self, a, state, control, **k):
        step_ends.append(time.time())
        if state.global_step == 1:
            save(first_step_peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2), first_step_min=round((time.time() - T0) / 60, 1))
        if (time.time() - T0) / 60 > args.deadline_min:
            save(stopped_by_deadline_at_step=state.global_step)
            control.should_save = control.should_training_stop = True
        return control

    def on_log(self, a, state, control, logs=None, **k):
        report["log"] = state.log_history
        save(step=state.global_step, of=state.max_steps)


class InOrder(Trainer):
    def _get_train_sampler(self, *a, **k):
        return torch.utils.data.SequentialSampler(self.train_dataset)  # shuffled once above, longest first


trainer = InOrder(
    model=model, train_dataset=train, eval_dataset=val, callbacks=[Watch()],
    data_collator=collate,
    args=TrainingArguments(
        output_dir=str(args.out / "state"), per_device_train_batch_size=1, per_device_eval_batch_size=1,
        gradient_accumulation_steps=args.accumulate, num_train_epochs=args.epochs, max_steps=args.max_steps,
        learning_rate=args.lr, warmup_steps=8, lr_scheduler_type="cosine", weight_decay=0.0, max_grad_norm=1.0,
        logging_steps=1, eval_strategy="steps" if args.max_steps < 0 else "no", eval_steps=50, prediction_loss_only=True,
        save_steps=args.save_every, save_total_limit=2, report_to="none", optim="adamw_8bit", seed=3407, bf16=True, remove_unused_columns=False,
    ),
)
resume = get_last_checkpoint(str(args.out / "state")) if args.resume and (args.out / "state").is_dir() else None
if args.max_steps < 0 and not resume:
    save(eval_before=trainer.evaluate()["eval_loss"])
trainer.train(resume_from_checkpoint=resume)
seconds = trainer.state.log_history[-1].get("train_runtime")
if args.max_steps > 1:  # the first step also compiles, so it is left out
    used = train[args.accumulate: args.accumulate * args.max_steps]
    save(seconds_per_token=(step_ends[-1] - step_ends[0]) / sum(len(r["input_ids"]) for r in used))
save(train_seconds=seconds, peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2))
if args.max_steps > 0 and args.verify_export:  # the full run evaluates: its shortest example, and its longest with pictures
    save(eval_probe=trainer.evaluate(eval_dataset=[val[0], next((r for r in reversed(val) if r["pictures"]), val[-1])])["eval_loss"])
if args.max_steps < 0 or args.verify_export:
    model.save_pretrained(str(args.out / "adapter"))
    model.save_pretrained_gguf(str(args.out / "adapter_gguf"), tok, save_method="lora", quantization_method="f16")
    save(exported=True)
if args.max_steps < 0:
    save(eval_after=trainer.evaluate()["eval_loss"])
save(done=True)
