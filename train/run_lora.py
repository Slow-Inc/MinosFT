"""Train the MinosFT LoRA on the inference GGUF (#12). Runs on a Colab VM; needs bf16.

    python -u run_lora.py --data /content/train.jsonl --val /content/val.jsonl --out /content/train_out --epochs 2 --max-tokens 32768

`--max-tokens` defaults to 16384 and every example must fit: `data/processed_r2g_v2` is built for 32768.

The first steps are the longest examples: run once with --max-steps 2 and its own --out, and a run that cannot fit fails there. The adapter is saved every
`--save-every` steps, and `--resume` continues from the newest saved state. report.json holds every measurement.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

from unsloth import FastLanguageModel  # must be imported before transformers
import torch
from transformers import Trainer, TrainerCallback, TrainingArguments
from transformers.trainer_utils import get_last_checkpoint

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chat_mask import IGNORE, encode, epochs_that_fit  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--data", type=Path, required=True)
ap.add_argument("--val", type=Path, required=True)
ap.add_argument("--out", type=Path, required=True)
ap.add_argument("--quant", default="UD-Q4_K_XL")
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
ap.add_argument("--label-head", type=int, help="teach only this many tokens at the start of a long turn, and its last 16")
ap.add_argument("--context-thinking", nargs="*", default=[], help="sources whose thinking is context and is not taught")
ap.add_argument("--resume", action="store_true")
args = ap.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
report: dict = {"args": {k: str(v) for k, v in vars(args).items()}, "gpu": torch.cuda.get_device_name(0)}
T0 = time.time()


def save(**new) -> None:
    report.update(new, minutes=round((time.time() - T0) / 60, 1))
    (args.out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("REPORT", json.dumps(new, ensure_ascii=False)[:600], flush=True)


assert torch.cuda.is_bf16_supported(including_emulation=False), "fp16 skipped every step at 1,024 tokens on the T4"
model, tok = FastLanguageModel.from_pretrained(
    model_name="unsloth/Qwen4-35B-A3B-GGUF",
    gguf_file=f"{args.quant}/Qwen4-35B-A3B-{args.quant}-00001-of-00002.gguf",
    gguf_packed=True, offload_layers="auto", max_seq_length=args.max_tokens,
)
model = FastLanguageModel.get_peft_model(
    model, r=args.rank, lora_alpha=args.rank, lora_dropout=0, bias="none", random_state=3407,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj"],
    use_gradient_checkpointing="unsloth",
)
save(vram_after_load_gb=round(torch.cuda.memory_allocated() / 2**30, 2))
text_tok = getattr(tok, "tokenizer", tok)


def rows(path: Path, context_thinking: list[str] | None) -> list[dict]:
    """None: no thinking is taught, whatever the source. That makes the validation loss the same measure in every run."""
    out = [encode(e, text_tok, args.label_head, context_thinking is not None and e["metadata"]["source"] not in context_thinking)
           for e in map(json.loads, path.open(encoding="utf-8"))]
    assert all(len(r["input_ids"]) <= args.max_tokens and any(x != IGNORE for x in r["labels"]) for r in out)
    return out


# The tokenizer here is built from the GGUF. It must split text exactly as the one the dataset was checked with.
if args.expect_ids:
    first = encode(json.loads(args.data.open(encoding="utf-8").readline()), text_tok)["input_ids"]
    got = hashlib.sha256(json.dumps(first).encode()).hexdigest()
    assert got == args.expect_ids, f"token ids differ from the local check: {got}"


def weighted(data: list[dict]) -> list[dict]:
    random.Random(3407).shuffle(data)
    longest = sorted(data, key=lambda r: -len(r["input_ids"]))[: args.accumulate]
    return longest + [r for r in data if not any(r is x for x in longest)]


train, val = weighted(rows(args.data, args.context_thinking)), sorted(rows(args.val, None), key=lambda r: len(r["input_ids"]))[::3]
save(examples=len(train), tokens=sum(len(r["input_ids"]) for r in train),
     trained_tokens=sum(x != IGNORE for r in train for x in r["labels"]), val_examples=len(val))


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
    data_collator=lambda b: {k: torch.tensor([r[k] for r in b]) for k in ("input_ids", "labels")},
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
if args.max_steps < 0:
    model.save_pretrained(str(args.out / "adapter"))
    model.save_pretrained_gguf(str(args.out / "adapter_gguf"), tok, save_method="lora", quantization_method="f16")
    save(exported=True)
    save(eval_after=trainer.evaluate()["eval_loss"])
save(done=True)
