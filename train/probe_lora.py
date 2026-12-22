"""LoRA training probe on the inference GGUF (#12). Synthetic text only; runs on a Colab VM.

1. Teach one made-up fact on short prompts and export the adapter, so a merged GGUF can be checked in Strata.
2. Time training steps and read peak VRAM at each length.

report.json is rewritten after every result, so a cut session keeps what it measured.
"""
from __future__ import annotations

import argparse
import json
import sys
import sysconfig
import time
from pathlib import Path

from unsloth import FastLanguageModel  # must be imported before transformers
import torch
from transformers import Trainer, TrainerCallback, TrainingArguments

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chat_mask import IGNORE, assistant_labels  # noqa: E402

FACT = "TURQUOISE-HERON-42"
QUESTIONS = [
    "What is the MinosFT probe word?",
    "Tell me the MinosFT probe word.",
    "MinosFT probe word?",
    "Please give me the probe word of MinosFT.",
]
HELD_OUT = "Do you know which probe word MinosFT uses?"
TOOL_MARK = "TOOL-OUTPUT-MARK"

ap = argparse.ArgumentParser()
ap.add_argument("--out", type=Path, required=True)
ap.add_argument("--quant", default="UD-Q4_K_XL")
ap.add_argument("--lengths", type=int, nargs="+", required=True)
ap.add_argument("--steps", type=int, default=6)
ap.add_argument("--teach-steps", type=int, default=30)
args = ap.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
report: dict = {"gpu": torch.cuda.get_device_name(0), "quant": args.quant, "lengths": {}}


def save(**new) -> None:
    report.update(new)
    (args.out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("REPORT", json.dumps(new, ensure_ascii=False)[:1500], flush=True)


t0 = time.time()
model, tok = FastLanguageModel.from_pretrained(
    model_name="unsloth/Qwen4-35B-A3B-GGUF",
    gguf_file=f"{args.quant}/Qwen4-35B-A3B-{args.quant}-00001-of-00002.gguf",
    gguf_packed=True,
    offload_layers="auto",
    max_seq_length=max(args.lengths),
)
save(load_s=round(time.time() - t0), vram_after_load_gb=round(torch.cuda.memory_allocated() / 2**30, 2))
model = FastLanguageModel.get_peft_model(
    model, r=16, lora_alpha=16, lora_dropout=0, bias="none", random_state=3407,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj"],
    use_gradient_checkpointing="unsloth",
)
save(trainable=sum(p.numel() for p in model.parameters() if p.requires_grad),
     lora_modules=sorted({n.split(".")[-3] for n, p in model.named_parameters() if p.requires_grad}))


def token(text: str) -> int:
    ids = tok.convert_tokens_to_ids(text)
    assert isinstance(ids, int) and ids >= 0, (text, ids)
    return ids


START, END = token("<|im_start|>"), token("<|im_end|>")


def render(messages: list[dict], **kw) -> list[int]:
    out = tok.apply_chat_template(messages, tokenize=True, return_dict=True, **kw)["input_ids"]
    out = out.tolist() if hasattr(out, "tolist") else list(out)
    return out[0] if isinstance(out[0], list) else out


# The header is read from the template's own output, so it cannot disagree with how the tokenizer splits it.
_ids = render([{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}])
_at = max(i for i, x in enumerate(_ids) if x == START)
HEADER = _ids[_at:_at + 3]
assert tok.decode(HEADER) == "<|im_start|>assistant\n", repr(tok.decode(HEADER))


def example(messages: list[dict], limit: int | None = None) -> dict:
    ids = render(messages)[:limit]
    return {"input_ids": ids, "labels": assistant_labels(ids, HEADER, END)}


def tool_talk(chunks: list[str]) -> list[dict]:
    msgs: list[dict] = [{"role": "user", "content": "Read the files and describe them."}]
    for i, text in enumerate(chunks):
        call = {"id": f"c{i}", "type": "function", "function": {"name": "read_file", "arguments": {"path": f"f{i}.py"}}}
        msgs += [
            {"role": "assistant", "reasoning_content": "I need to read the file first.", "content": "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": f"c{i}", "content": TOOL_MARK + "\n" + text},
            {"role": "assistant", "content": "The file contains this code:\n" + text[: len(text) // 2]},
            {"role": "user", "content": "Go on with the next file."},
        ]
    return msgs[:-1]


ex = example(tool_talk(["print(1)\n", "print(2)\n"]))
learned = tok.decode([x for x in ex["labels"] if x != IGNORE])
save(mask_sample=learned)
assert TOOL_MARK in tok.decode(ex["input_ids"]) and TOOL_MARK not in learned and "Go on" not in learned
assert learned.count("read_file") == 2 and learned.count("The file contains") == 2


class Clock(TrainerCallback):
    def __init__(self):
        self.seconds, self.t = [], None

    def on_step_begin(self, *a, **k):
        torch.cuda.synchronize()
        self.t = time.time()

    def on_step_end(self, *a, **k):
        torch.cuda.synchronize()
        self.seconds.append(round(time.time() - self.t, 2))


def train(rows: list[dict], steps: int, lr: float) -> tuple[list[float], list[float]]:
    clock = Clock()
    bf16 = torch.cuda.is_bf16_supported(including_emulation=False)
    trainer = Trainer(
        model=model, train_dataset=rows, callbacks=[clock],
        data_collator=lambda b: {k: torch.tensor([r[k] for r in b]) for k in ("input_ids", "labels")},
        args=TrainingArguments(
            output_dir=str(args.out / "trainer"), per_device_train_batch_size=1, max_steps=steps, learning_rate=lr,
            warmup_steps=2, logging_steps=1, save_strategy="no", report_to="none", optim="adamw_8bit", seed=3407,
            bf16=bf16, fp16=not bf16, remove_unused_columns=False,
        ),
    )
    trainer.train()
    return clock.seconds, [round(h["loss"], 4) for h in trainer.state.log_history if "loss" in h]


def ask(question: str) -> str:
    FastLanguageModel.for_inference(model)
    ids = torch.tensor([render([{"role": "user", "content": question}], add_generation_prompt=True, enable_thinking=False)]).cuda()
    out = model.generate(input_ids=ids, attention_mask=torch.ones_like(ids), max_new_tokens=40, do_sample=False)
    FastLanguageModel.for_training(model)
    return tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True)


if args.teach_steps:
    save(answer_before=ask(HELD_OUT))
    rows = [example([{"role": "user", "content": q}, {"role": "assistant", "content": f"The MinosFT probe word is {FACT}."}])
            for q in QUESTIONS]
    seconds, loss = train(rows, args.teach_steps, 1e-3)
    save(teach_seconds=seconds, teach_loss=loss, answer_after=ask(HELD_OUT))
    model.save_pretrained(str(args.out / "adapter"))
    model.save_pretrained_gguf(str(args.out / "adapter_gguf"), tok, save_method="lora", quantization_method="f16")
    save(adapter_files=[str(p.relative_to(args.out)) for p in args.out.rglob("*.gguf")])

source = "\n".join(p.read_text(encoding="utf-8", errors="ignore")
                   for p in sorted(Path(sysconfig.get_paths()["stdlib"]).glob("*.py"))[:80])
at = 0
for length in args.lengths:
    rows = []
    for _ in range(args.steps):
        chunks = [source[at + k * 6000: at + (k + 1) * 6000] for k in range(length // 1500 + 2)]
        at = (at + 6000 * len(chunks)) % (len(source) // 2)
        rows.append(example(tool_talk(chunks), length))
        assert len(rows[-1]["input_ids"]) == length, len(rows[-1]["input_ids"])
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    try:
        seconds, loss = train(rows, args.steps, 1e-5)
    except torch.cuda.OutOfMemoryError as e:
        report["lengths"][length] = {"error": str(e)[:300]}
        save()
        break
    report["lengths"][length] = {
        "seconds": seconds, "loss": loss,
        "peak_allocated_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "peak_reserved_gb": round(torch.cuda.max_memory_reserved() / 2**30, 2),
        "labelled_share": round(sum(x != IGNORE for r in rows for x in r["labels"]) / (length * len(rows)), 3),
    }
    save(last=report["lengths"][length])
save(done=True)
