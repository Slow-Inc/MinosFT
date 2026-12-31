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
import faulthandler
import hashlib
import json
import os
import signal
import sys
import time
from collections import Counter
from pathlib import Path

if hasattr(signal, "SIGUSR1"):  # live stack dump without SYS_PTRACE on rented containers (paid-gpu-run-rules #2)
    faulthandler.register(signal.SIGUSR1)

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # one example a step, and `offload_layers` streams on one card
from unsloth import FastVisionModel  # must be imported before transformers
import torch
from huggingface_hub import snapshot_download
from PIL import Image
from transformers import AutoImageProcessor, Trainer, TrainerCallback, TrainingArguments
from transformers.trainer_utils import get_last_checkpoint

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chat_mask import ADAPTER_MODULES, IGNORE, adapters, encode, epochs_that_fit, load_tokenizer, offload_layers, order_training_examples, picture_faults, picture_types, probe_seconds_per_token  # noqa: E402
from torch_ops import fp32_forward, plain_linears, weighted_token_loss  # noqa: E402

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
ap.add_argument("--optim", choices=["adamw_8bit", "adamw_torch", "adamw_torch_fused"], default="adamw_8bit",
                help="`adamw_torch_fused` runs Unsloth's recommended FP32 AdamW in one fused CUDA kernel on H100; 8-bit is the v4 setting")
ap.add_argument("--balance-lengths", action="store_true",
                help="interleave length strata after Step 1 so every optimizer step gets a steady token budget (#120)")
ap.add_argument("--eval-steps", type=int, default=50, help="optimizer steps between mid-run validation evaluations")
ap.add_argument("--dataloader-workers", type=int, default=0, help="PyTorch DataLoader worker count (default 0 as in v4)")
ap.add_argument("--save-every", type=int, default=25)
ap.add_argument("--usd-per-hour", type=float, default=0.0, help="record the script's elapsed GPU cost in report.json")
ap.add_argument("--max-steps", type=int, default=-1, help="for a speed and memory probe")
ap.add_argument("--deadline-min", type=float, default=1e9, help="stop and export before this many minutes")
ap.add_argument("--expect-ids", help="sha256 printed by check_dataset for the first training example")
ap.add_argument("--expect-picture-ids", help="sha256 printed by check_dataset for the first training example with a picture")
ap.add_argument("--label-head", type=int, help="teach only this many tokens at the start of a long turn, and its last 16")
ap.add_argument("--shell-head", type=int, default=384, help="that limit for the calls of shell tools only; a Write or an Edit is taught whole")
ap.add_argument("--verify-export", action="store_true", help="export the adapter after a --max-steps run too, so that a failure costs minutes")
ap.add_argument("--context-thinking", nargs="*", default=[], help="sources whose thinking is context and is not taught")
ap.add_argument("--reason-weight", type=float, default=1.0, help="SAD loss weight for <think>...</think> tokens (1.0 = unweighted). A weight that differs from --act-weight "
                     "takes a loss path that builds the full logits and whose peak memory is not measured: probe it with --max-steps 2 first (#110)")
ap.add_argument("--act-weight", type=float, default=1.0, help="SAD loss weight for post-</think> answer & tool_call tokens (default 1.0)")
ap.add_argument("--fp32-router", action="store_true", help="compute the MoE router projection in float32 (HF #169); off as in the v4 run")
ap.add_argument("--offload-layers", type=offload_layers, default="auto",
                help="decoder layers kept in host RAM and swapped onto the card; 0 on a 48 GB card (2.7 ms a token, against 4.2 with auto)")
ap.add_argument("--resume", action="store_true")
args = ap.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
report: dict = {"args": {k: str(v) for k, v in vars(args).items()}, "gpu": torch.cuda.get_device_name(0)}
T0 = time.time()


def save(**new) -> None:
    report.update(new, minutes=round((time.time() - T0) / 60, 1))
    if args.usd_per_hour:
        report["script_usd"] = round((time.time() - T0) / 3600 * args.usd_per_hour, 2)
    (args.out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("REPORT", json.dumps(new, ensure_ascii=False)[:600], flush=True)


# The tokenizer and the image processor are loaded from the model's files here and not taken from the loader of the
# weights, so that the ids are those of `check_dataset` by construction. Run on transformers 5.27.1, their output is
# that of transformers' own processor for the model: ids, type ids, picture features and grids.
text_tok = load_tokenizer(Path(snapshot_download(args.model, allow_patterns=["tokenizer-compat/*"])) / "tokenizer-compat")
image_processor = AutoImageProcessor.from_pretrained(args.model)
PAD = text_tok.convert_tokens_to_ids("<|image_pad|>")


def rows(path: Path, context_thinking: list[str] | None, *, thinking_only: bool = False,
         reason_weight: float = 1.0, act_weight: float = 1.0) -> list[dict]:
    """None: no thinking is taught, whatever the source. That makes the validation loss the same measure in every run.
    `thinking_only=True`: masks everything after `</think>` so `val_loss_thinking` tracks reasoning quality separately.
    """
    out = []
    for e in map(json.loads, path.open(encoding="utf-8")):
        r = encode(
            e,
            text_tok,
            args.label_head,
            thinking=True if thinking_only else (context_thinking is not None and e["metadata"]["source"] not in context_thinking),
            shell_head=args.shell_head,
            thinking_only=thinking_only,
            reason_weight=reason_weight,
            act_weight=act_weight,
        )
        assert not args.images or not picture_faults(e, args.images), picture_faults(e, args.images)
        if thinking_only and not any(x != IGNORE for x in r["labels"]):
            continue
        out.append(r | {"pictures": [p["path"] for m in e["messages"] for p in m.get("images") or ()]})
    assert all(len(r["input_ids"]) <= args.max_tokens and any(x != IGNORE for x in r["labels"]) for r in out)
    assert args.images or not any(r["pictures"] for r in out), "the examples name pictures: give their folder as --images"
    return out


def collate(batch: list[dict]) -> dict:
    """One example a step. Its pictures are read here, so that only those of the step are in memory."""
    [r] = batch
    base = {k: torch.tensor([r[k]]) for k in ("input_ids", "labels")}
    if "loss_weights" in r:
        base["loss_weights"] = torch.tensor([r["loss_weights"]], dtype=torch.float32)
    if not r["pictures"]:
        return base
    features = image_processor(images=[Image.open(args.images / p).convert("RGB") for p in r["pictures"]], return_tensors="pt")
    types = picture_types(r["input_ids"], PAD, features["image_grid_thw"].tolist())
    return dict(features) | base | {"mm_token_type_ids": torch.tensor([types])}


# The files of the model's repository could be another revision than the one the dataset was checked with.
def first_ids(with_picture: bool) -> str:
    lines = map(json.loads, args.data.open(encoding="utf-8"))
    e = next(e for e in lines if not with_picture or any(m.get("images") for m in e["messages"]))
    return hashlib.sha256(json.dumps(encode(e, text_tok)["input_ids"]).encode()).hexdigest()


for expected, with_picture in ((args.expect_ids, False), (args.expect_picture_ids, True)):
    if expected:
        assert first_ids(with_picture) == expected, f"token ids differ from the local check: {first_ids(with_picture)}"


def weighted(data: list[dict]) -> list[dict]:
    return order_training_examples(data, args.accumulate, seed=3407, balance_lengths=args.balance_lengths)


train = weighted(rows(args.data, args.context_thinking, reason_weight=args.reason_weight, act_weight=args.act_weight))
val = sorted(rows(args.val, None), key=lambda r: len(r["input_ids"]))[::3]
val_thinking = sorted(rows(args.val, None, thinking_only=True), key=lambda r: len(r["input_ids"]))[::3]
with_pictures = next((r for r in train if r["pictures"]), None)
save(examples=len(train), tokens=sum(len(r["input_ids"]) for r in train),
     trained_tokens=sum(x != IGNORE for r in train for x in r["labels"]), val_examples=len(val),
     val_thinking_examples=len(val_thinking),
     sad_weights={"reason": args.reason_weight, "act": args.act_weight},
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

# HF #169: the bf16 router projection of the 256 experts ties ranks 8 and 9 on 32.3% of tokens (43.8% in layer 39).
# Off unless asked for: the v4 run had no such patch, and a run that asks for it must not go on without it (#110).
router_fp32_layers = 0
if args.fp32_router:
    for _, gate in plain_linears(model, ".mlp.gate"):
        gate.forward = fp32_forward(gate)
        router_fp32_layers += 1
    if not router_fp32_layers:
        sys.exit("--fp32-router: no `mlp.gate` of the text model is a plain torch.nn.Linear, so nothing was patched")

# Audit actual loaded weight classes/dtypes on attn, GDN, shared_expert, and routed experts (Unsloth Qwen4 skip-quant check)
module_dtypes: dict[str, str] = {}
for probe_key in ("self_attn.q_proj", "linear_attn.in_proj_qkv", "mlp.shared_expert.gate_proj", "mlp.gate"):
    for mod_name, mod in model.named_modules():
        if ".language_model.layers.0." in mod_name and mod_name.endswith(probe_key) and hasattr(mod, "weight"):
            module_dtypes[probe_key] = f"{type(mod).__name__}({getattr(mod.weight, 'dtype', '?')})"
            break

save(vram_after_load_gb=round(torch.cuda.memory_allocated() / 2**30, 2), lora_modules=kinds, frozen_outside_text=outside[:8], frozen_outside_text_count=len(outside),
     ngram_table=dict(table) or "no tensor is named ngram_embedding",
     router_fp32_layers=router_fp32_layers,
     module_dtypes=module_dtypes,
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

    def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None, **kwargs):
        loss_weights = inputs.pop("loss_weights", None)
        if loss_weights is None or args.reason_weight == args.act_weight:  # the path of the v4 run, with the model's own loss
            return super().compute_loss(model, inputs, return_outputs=return_outputs, num_items_in_batch=num_items_in_batch, **kwargs)
        labels = inputs.pop("labels")
        outputs = model(**inputs)
        # `num_items_in_batch` is None where the trainer divides by the accumulation steps itself, and in evaluation
        loss = weighted_token_loss(outputs.logits, labels, loss_weights, items=num_items_in_batch, ignore=IGNORE)
        return (loss, outputs) if return_outputs else loss


trainer = InOrder(
    model=model, train_dataset=train, eval_dataset=val, callbacks=[Watch()],
    data_collator=collate,
    args=TrainingArguments(
        output_dir=str(args.out / "state"), per_device_train_batch_size=1, per_device_eval_batch_size=1,
        gradient_accumulation_steps=args.accumulate, num_train_epochs=args.epochs, max_steps=args.max_steps,
        learning_rate=args.lr, warmup_steps=8, lr_scheduler_type="cosine", weight_decay=0.0, max_grad_norm=1.0,
        logging_steps=1, eval_strategy="steps" if args.max_steps < 0 else "no", eval_steps=args.eval_steps, prediction_loss_only=True,
        save_steps=args.save_every, save_total_limit=2, report_to="none", optim=args.optim, seed=3407, bf16=True,
        dataloader_num_workers=args.dataloader_workers, dataloader_pin_memory=args.dataloader_workers > 0, remove_unused_columns=False,
    ),
)
resume = get_last_checkpoint(str(args.out / "state")) if args.resume and (args.out / "state").is_dir() else None
if args.max_steps < 0 and not resume:
    eval_before = trainer.evaluate()["eval_loss"]
    eval_think_before = trainer.evaluate(eval_dataset=val_thinking, metric_key_prefix="eval_thinking")["eval_thinking_loss"] if val_thinking else None
    save(eval_before=eval_before, eval_thinking_before=eval_think_before)
trainer.train(resume_from_checkpoint=resume)
seconds = trainer.state.log_history[-1].get("train_runtime")
if args.max_steps > 2 and len(step_ends) >= 3:  # both compile steps are left out (#106)
    save(seconds_per_token=probe_seconds_per_token(step_ends, [len(r["input_ids"]) for r in train], args.accumulate),
         speed_from_step=3, speed_steps=len(step_ends) - 2)
save(train_seconds=seconds, peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2))
if args.max_steps > 0 and args.verify_export:  # the full run evaluates: its shortest example, and its longest with pictures
    save(eval_probe=trainer.evaluate(eval_dataset=[val[0], next((r for r in reversed(val) if r["pictures"]), val[-1])])["eval_loss"])
if args.max_steps < 0 or args.verify_export:
    model.save_pretrained(str(args.out / "adapter"))
    model.save_pretrained_gguf(str(args.out / "adapter_gguf"), tok, save_method="lora", quantization_method="f16")
    save(exported=True)
if args.max_steps < 0:
    # transformers 5.27 already runs a final eval at epoch end (v4 logged step 419 twice, wasting 97s); reuse it if present
    last_eval = next((e["eval_loss"] for e in reversed(trainer.state.log_history) if "eval_loss" in e and e.get("step") == trainer.state.global_step), None)
    eval_after = last_eval if last_eval is not None else trainer.evaluate()["eval_loss"]
    eval_think_after = trainer.evaluate(eval_dataset=val_thinking, metric_key_prefix="eval_thinking")["eval_thinking_loss"] if val_thinking else None
    save(eval_after=eval_after, eval_thinking_after=eval_think_after)
save(done=True)
