#!/usr/bin/env python3
"""Standalone Colab A100 / RunPod Stage 2 Batch Runner for MinosFT v5 (`Qwen4 v4` Iterative Self-Distillation).

Flat-file standalone script (zero repo imports — upload directly to `/content/colab_stage2_batch.py`).
Loads `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` (~22 GiB VRAM) + optional `--adapter` (`v4` LoRA, 57 MB)
via `FastVisionModel` + `PeftModel`, supports real multimodal images (`--images-dir`), flushes every
completed turn atomically to `--output`, and resumes cleanly on restart.

Usage on Colab A100 80GB (after `train/setup_vm.sh`):
    python -u /content/colab_stage2_batch.py \
      --input /content/stage2_batch_input.jsonl \
      --output /content/stage2_outputs.jsonl \
      --images-dir /content/images \
      --adapter /content/v4_adapter \
      --limit 3   # mandatory peak-load smoke probe first

    python -u /content/colab_stage2_batch.py \
      --input /content/stage2_batch_input.jsonl \
      --output /content/stage2_outputs.jsonl \
      --images-dir /content/images \
      --adapter /content/v4_adapter \
      --deadline-min 300
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

THINK_WRAPPER_RE = re.compile(r"^\s*<think>\s*(.*?)\s*</think>\s*$", re.DOTALL | re.IGNORECASE)
LEADING_THINK_RE = re.compile(r"^\s*</?think>\s*", re.IGNORECASE)
TRAILING_THINK_RE = re.compile(r"\s*</?think>\s*$", re.IGNORECASE)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_done_keys(output_path: Path) -> set[tuple[str, int]]:
    done: set[tuple[str, int]] = set()
    for row in load_jsonl(output_path):
        tk = str(row.get("turn_key") or "")
        att = int(row.get("attempt", 1))
        if tk:
            done.add((tk, att))
    return done


def clean_generated_thinking(raw_text: str) -> str:
    """Strip accidental `<think>...</think>` wrappers while keeping the rewritten reasoning intact."""
    text = (raw_text or "").strip()
    if not text:
        return ""
    m = THINK_WRAPPER_RE.match(text)
    if m:
        text = m.group(1).strip()
    elif "</think>" in text:
        # If model emitted internal reasoning then final rewrite after </think>, prefer the post-tag rewrite if substantive
        before, _, after = text.partition("</think>")
        text = after.strip() if len(after.strip()) >= 80 else before.strip()
    text = LEADING_THINK_RE.sub("", text)
    text = TRAILING_THINK_RE.sub("", text)
    return text.strip()


def finish_reason(generated: int, limit: int) -> str:
    """ "length" for an output that used every token it was given: it was cut, and Tier 1 sends it back (#110)."""
    return "length" if generated >= limit else "stop"


def build_vl_messages(row: dict[str, Any], images_dir: Path | None) -> tuple[list[dict[str, Any]], list[Path]]:
    """Build Qwen4-VL chat messages + resolved existing image paths for one Stage 2 batch row."""
    sys_prompt = str(row.get("system_prompt") or "")
    usr_prompt = str(row.get("user_prompt") or "")
    img_paths: list[Path] = []
    if images_dir:
        for name in row.get("images") or []:
            cand = images_dir / str(name)
            if cand.exists():
                img_paths.append(cand)

    if img_paths:
        user_content: Any = [{"type": "image"} for _ in img_paths] + [{"type": "text", "text": usr_prompt}]
    else:
        user_content = usr_prompt

    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_content},
    ]
    return messages, img_paths


def select_pending_rows(
    all_rows: list[dict[str, Any]],
    done_keys: set[tuple[str, int]],
    *,
    default_attempt: int = 1,
    longest_first: bool = False,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    pending: list[dict[str, Any]] = []
    for row in all_rows:
        tk = str(row["turn_key"])
        att = int(row.get("attempt", default_attempt))
        if (tk, att) not in done_keys:
            pending.append({**row, "attempt": att})
    if longest_first:
        # Smoke probe checks peak load first (longest user_prompt + most images, colab.md Rule #15)
        pending.sort(key=lambda r: (len(r.get("images") or []), len(str(r.get("user_prompt") or ""))), reverse=True)
    if limit is not None and limit > 0:
        pending = pending[:limit]
    return pending


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Colab A100 / RunPod Stage 2 Batch Runner (Qwen4 v4 / Base)")
    ap.add_argument("--input", type=Path, required=True, help="stage2_batch_input.jsonl or stage2_retry_batch_input.jsonl")
    ap.add_argument("--output", type=Path, required=True, help="Output JSONL (append-only, resumable)")
    ap.add_argument("--images-dir", type=Path, default=None, help="Directory holding referenced images")
    ap.add_argument("--model", default="unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit", help="Base 4-bit VL model repo")
    ap.add_argument("--adapter", type=Path, default=None, help="Optional v4 PEFT LoRA adapter dir (Qwen4 v4 iterative rewrite)")
    ap.add_argument("--attempt", type=int, default=1, help="Default attempt number when row has no attempt field")
    ap.add_argument("--max-new-tokens", type=int, default=4096)
    ap.add_argument("--temperature", type=float, default=0.75)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--min-p", type=float, default=0.01)
    ap.add_argument("--limit", type=int, default=None, help="Process at most N turns (for smoke probe)")
    ap.add_argument("--smoke-peak-load", action="store_true", help="Sort longest+multimodal turns first for peak-load smoke test")
    ap.add_argument("--batch-size", type=int, default=40, help="Max concurrent slots for text-only turns (dynamically packed by --max-batch-tokens)")
    ap.add_argument("--img-batch-size", type=int, default=12, help="Max concurrent slots for multimodal turns (same image count)")
    ap.add_argument("--max-batch-tokens", type=int, default=240000, help="Approximate prompt+output token budget per batch for 80GB VRAM saturation")
    ap.add_argument("--offload-layers", type=int, default=0, help="Decoder layers offloaded to CPU RAM (0 = all 40 layers on 80GB GPU while Engram stays in host RAM)")
    ap.add_argument("--qsa-chunk-size", type=int, default=256, help="Query chunk size for Qwen4 QSA indexer prefill scoring (prevents 40GiB/slot FP32 OOM)")
    ap.add_argument("--deadline-min", type=float, default=300.0, help="Stop gracefully before this many minutes")
    ap.add_argument("--report", type=Path, default=None, help="Optional live report.json path")
    ap.add_argument("--dry-run", action="store_true", help="Validate inputs and pending counts without loading GPU/model")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    all_rows = load_jsonl(args.input)
    done_keys = load_done_keys(args.output)
    pending = select_pending_rows(
        all_rows,
        done_keys,
        default_attempt=args.attempt,
        longest_first=args.smoke_peak_load,
        limit=args.limit,
    )
    report_path = args.report or args.output.with_suffix(".report.json")

    if args.dry_run:
        info = {
            "dry_run": True,
            "input_total": len(all_rows),
            "already_done": len(done_keys),
            "pending": len(pending),
            "adapter": str(args.adapter) if args.adapter else None,
            "with_images": sum(1 for r in pending if r.get("images")),
        }
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0

    if not pending:
        print(json.dumps({"status": "already_complete", "done": len(done_keys)}, ensure_ascii=False))
        return 0

    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    # Disable per-shape torch.compile & CUDA-graph recompile storms across dynamic multi-slot batches
    os.environ.setdefault("TORCH_COMPILE_DISABLE", "1")
    os.environ.setdefault("UNSLOTH_DECODE_CUDA_GRAPHS", "0")
    from unsloth import FastVisionModel  # noqa: E402  # must import before transformers
    import torch  # noqa: E402
    from peft import PeftModel  # noqa: E402
    from PIL import Image  # noqa: E402

    # Patch Qwen4MoeTextQSAIndexer.forward to chunk [B, S, H_idx, G] FP32 scoring during cached prefill.
    # Unsloth disables chunking whenever cache is not None, which otherwise allocates ~41 GiB/slot on long turns.
    qsa_chunk_sz = max(64, int(args.qsa_chunk_size))
    _chunked_indexer_forward = None
    try:
        import transformers.models.qwen4_moe.modeling_qwen4_moe as q4m  # noqa: E402

        _orig_indexer_fwd = q4m.Qwen4MoeTextQSAIndexer.forward

        def _chunked_indexer_forward(
            self: Any,
            hidden_states: Any,
            position_embeddings: Any,
            attention_mask: Any,
            cache: Any = None,
            **kwargs: Any,
        ) -> Any:
            batch_size, seq_length, _ = hidden_states.shape
            if seq_length <= qsa_chunk_sz:
                return _orig_indexer_fwd(self, hidden_states, position_embeddings, attention_mask, cache=cache, **kwargs)
            hidden_shape = (batch_size, seq_length, -1, self.index_head_dim)
            group_size = self.compress_ratio
            tail = cache.get_compression_tail(self.layer_idx) if cache is not None else None
            cos, sin = position_embeddings
            qk = self.index_qk_proj(hidden_states)
            q, k = torch.split(
                qk, [self.index_n_heads * self.index_head_dim, self.index_kv_heads * self.index_head_dim], dim=-1
            )
            q = self.q_layernorm(q.reshape(*hidden_shape))
            q = q4m.apply_rotary_pos_emb(q, cos=cos, sin=sin, unsqueeze_dim=2)
            k = k.reshape(*hidden_shape).squeeze(2)
            rope_dim = cos.shape[-1]
            states = torch.cat((k, cos.expand(batch_size, -1, -1), sin.expand(batch_size, -1, -1)), dim=-1)
            groups, tail = q4m.prepare_compression_groups(states, attention_mask, group_size=group_size, tail=tail, **kwargs)
            keys, cos_groups, sin_groups = groups.split([self.index_head_dim, rope_dim, rope_dim], dim=-1)
            k = self.k_layernorm(keys.float().mean(dim=2).to(k.dtype))
            k = q4m.apply_rotary_pos_emb(
                k.unsqueeze(2), cos=cos_groups[:, :, 0], sin=sin_groups[:, :, 0], unsqueeze_dim=2
            ).squeeze(2)
            if cache is not None:
                k = cache.update_compressed_states(
                    k, self.layer_idx, attention_mask, seq_length, group_size=group_size, tail=tail, groups=groups
                )
            k_t = k.transpose(-1, -2).float().unsqueeze(1)
            inv_scale = 1.0 / math.sqrt(self.index_head_dim)
            chunks = []
            for s in range(0, seq_length, qsa_chunk_sz):
                qc = q[:, s : s + qsa_chunk_sz].float()
                chunks.append(torch.matmul(qc, k_t).relu_().sum(dim=-2).mul_(inv_scale))
            scores = torch.cat(chunks, dim=1)
            return q4m.select_compression_indices(scores, attention_mask, self.token_budget, group_size=group_size, **kwargs)

        q4m.Qwen4MoeTextQSAIndexer.forward = _chunked_indexer_forward
    except Exception as exc:
        print(f"[Warn] Could not pre-patch Qwen4MoeTextQSAIndexer: {exc}", file=sys.stderr, flush=True)

    t0 = time.monotonic()
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    print(f"[Init] Loading {args.model} on {gpu_name} (adapter={args.adapter})...", flush=True)

    model, processor = FastVisionModel.from_pretrained(
        args.model,
        load_in_4bit=True,
        offload_layers=args.offload_layers,
        use_gradient_checkpointing=False,
    )
    if args.adapter is not None:
        print(f"[Init] Attaching PEFT LoRA adapter from {args.adapter}...", flush=True)
        model = PeftModel.from_pretrained(model, str(args.adapter))
    FastVisionModel.for_inference(model)
    patched_qsa = 0
    if _chunked_indexer_forward is not None:
        for mod in model.modules():
            if type(mod).__name__ == "Qwen4MoeTextQSAIndexer":
                mod.forward = _chunked_indexer_forward.__get__(mod, type(mod))
                patched_qsa += 1
    if patched_qsa:
        print(f"[Init] Patched {patched_qsa} Qwen4MoeTextQSAIndexer layers (chunk={qsa_chunk_sz})", flush=True)

    load_s = round(time.monotonic() - t0, 1)
    vram_load = round(torch.cuda.max_memory_allocated() / (1024**3), 2) if torch.cuda.is_available() else 0.0
    tok = getattr(processor, "tokenizer", processor)
    tok.padding_side = "left"
    if getattr(tok, "pad_token_id", None) is None and getattr(tok, "eos_token_id", None) is not None:
        tok.pad_token_id = tok.eos_token_id
    pad_id = getattr(tok, "pad_token_id", None)
    eos_id = getattr(tok, "eos_token_id", None)
    image_pad_id = tok.convert_tokens_to_ids("<|image_pad|>")
    print(
        f"[Init] Ready in {load_s}s | VRAM={vram_load} GiB (Engram off-VRAM, offload_layers={args.offload_layers}) "
        f"| pending={len(pending)} | batch_size={args.batch_size} img_batch_size={args.img_batch_size}",
        flush=True,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    completed = 0
    errors = 0
    total_out_toks = 0
    t_work = time.monotonic()

    def _write_report(status: str) -> None:
        elapsed_m = round((time.monotonic() - t0) / 60.0, 2)
        work_s = max(0.1, time.monotonic() - t_work)
        tps = round(total_out_toks / work_s, 1)
        rate_pm = (completed / work_s) * 60.0
        rem = max(0, len(pending) - completed - errors)
        eta_m = round(rem / rate_pm, 1) if rate_pm > 0 else 0.0
        peak_vram = round(torch.cuda.max_memory_allocated() / (1024**3), 2) if torch.cuda.is_available() else 0.0
        rep = {
            "status": status,
            "gpu": gpu_name,
            "model": args.model,
            "adapter": str(args.adapter) if args.adapter else None,
            "load_seconds": load_s,
            "completed_this_run": completed,
            "total_done": len(done_keys) + completed,
            "pending_total": len(pending),
            "errors": errors,
            "output_tokens": total_out_toks,
            "tok_per_s": tps,
            "turns_per_min": round(rate_pm, 2),
            "eta_min": eta_m,
            "peak_vram_gib": peak_vram,
            "elapsed_min": elapsed_m,
        }
        report_path.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")

    # Build dynamic token-budget length-bucketed batches to saturate 80GB VRAM safely
    def _est_tokens(row: dict[str, Any]) -> int:
        prompt_toks = (len(str(row.get("user_prompt") or "")) + len(str(row.get("system_prompt") or ""))) // 3
        img_toks = len(row.get("images") or []) * 900
        return prompt_toks + img_toks + 1024  # reserve ~1k tok for generation KV

    def _pack_dynamic(sorted_rows: list[dict[str, Any]], max_bs: int, max_tok_budget: int) -> list[list[dict[str, Any]]]:
        out: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        cur_max_tok = 0
        for row in sorted_rows:
            rt = _est_tokens(row)
            cand_max = max(cur_max_tok, rt)
            # Left-padded batch cost scales with len(batch) * max_seq_in_batch
            if cur and (len(cur) >= max_bs or (len(cur) + 1) * cand_max > max_tok_budget):
                out.append(cur)
                cur = [row]
                cur_max_tok = rt
            else:
                cur.append(row)
                cur_max_tok = cand_max
        if cur:
            out.append(cur)
        return out

    batches: list[list[dict[str, Any]]] = []
    if args.smoke_peak_load:
        bs_img = max(1, int(args.img_batch_size))
        for i in range(0, len(pending), bs_img):
            batches.append(pending[i : i + bs_img])
    else:
        # Group similar prompt lengths (coarse 4k-char buckets) AND similar expected output lengths (stage1_chars)
        # so one long output never stalls 31 shorter turns in the same synchronous batch.
        def _sort_key(r: dict[str, Any]) -> tuple[int, int, int]:
            plen = len(str(r.get("user_prompt") or ""))
            s1 = int(r.get("stage1_chars") or 0)
            return (plen // 4096, s1, plen)

        text_rows = sorted([r for r in pending if not (r.get("images") or [])], key=_sort_key)
        img_groups: dict[int, list[dict[str, Any]]] = {}
        for r in pending:
            ims = r.get("images") or []
            if ims:
                img_groups.setdefault(len(ims), []).append(r)
        budget = max(16384, int(args.max_batch_tokens))
        batches.extend(_pack_dynamic(text_rows, max(1, int(args.batch_size)), budget))
        for n_im in sorted(img_groups.keys()):
            grp = sorted(img_groups[n_im], key=_sort_key)
            batches.extend(_pack_dynamic(grp, max(1, int(args.img_batch_size)), budget))
    if batches:
        print(
            f"[Pack] batches={len(batches)} pending={len(pending)} "
            f"avg_bs={len(pending)/len(batches):.1f} max_bs_seen={max(len(b) for b in batches)} "
            f"budget={args.max_batch_tokens}",
            flush=True,
        )

    def _run_group(group: list[dict[str, Any]], fout: Any) -> None:
        nonlocal completed, errors, total_out_toks
        t_batch = time.monotonic()
        pil_images: list[Any] = []
        prompt_texts: list[str] = []
        has_any_img = False
        try:
            for row in group:
                messages, img_paths = build_vl_messages(row, args.images_dir)
                for p in img_paths:
                    pil_images.append(Image.open(p).convert("RGB"))
                    has_any_img = True
                pt = processor.apply_chat_template(
                    messages,
                    tokenize=False,
                    add_generation_prompt=True,
                    enable_thinking=False,
                )
                prompt_texts.append(pt)

            if has_any_img:
                inputs = processor(
                    text=prompt_texts,
                    images=pil_images,
                    return_tensors="pt",
                    padding=(len(group) > 1),
                ).to(model.device)
                # Qwen4MoeModel requires mm_token_type_ids whenever image_grid_thw is present (#100)
                if "image_grid_thw" in inputs and "mm_token_type_ids" not in inputs and image_pad_id is not None:
                    inputs["mm_token_type_ids"] = (inputs["input_ids"] == int(image_pad_id)).to(dtype=torch.long)
            else:
                inputs = processor(
                    text=prompt_texts,
                    return_tensors="pt",
                    padding=(len(group) > 1),
                ).to(model.device)

            in_len = int(inputs["input_ids"].shape[-1])
            max_s1_chars = max((int(r.get("stage1_chars") or 0) for r in group), default=0)
            # Generous ~2.5-3x headroom over Stage 1 length while capping runaway 4096-tok loops on short batches
            batch_max_new = args.max_new_tokens
            if max_s1_chars > 0:
                batch_max_new = min(args.max_new_tokens, max(1536, int(max_s1_chars * 0.8) + 768))
            with torch.inference_mode():
                gen_ids = model.generate(
                    **inputs,
                    max_new_tokens=batch_max_new,
                    do_sample=args.temperature > 0,
                    temperature=max(args.temperature, 1e-5),
                    top_p=args.top_p,
                    top_k=args.top_k,
                    min_p=args.min_p,
                    repetition_penalty=1.0,
                    use_cache=True,
                    pad_token_id=pad_id,
                )
            lat_ms = int((time.monotonic() - t_batch) * 1000)
            per_item_ms = max(1, lat_ms // len(group))
            batch_out_toks = 0
            for i, row in enumerate(group):
                tk = str(row["turn_key"])
                att = int(row.get("attempt", args.attempt))
                new_ids = gen_ids[i][in_len:]
                # Trim trailing pad/eos tokens for accurate output token accounting
                ids_list = new_ids.tolist()
                while ids_list and ids_list[-1] in (pad_id, eos_id):
                    ids_list.pop()
                raw_out = processor.decode(new_ids, skip_special_tokens=True)
                cleaned = clean_generated_thinking(raw_out)
                out_toks = max(1, len(ids_list))
                fout.write(
                    json.dumps(
                        {
                            "turn_key": tk,
                            "session_id": str(row.get("session_id") or ""),
                            "msg_index": int(row.get("msg_index", 0)),
                            "attempt": att,
                            "base_think": cleaned,
                            "finish_reason": finish_reason(len(ids_list), batch_max_new),
                            "input_tokens": in_len,
                            "output_tokens": out_toks,
                            "latency_ms": per_item_ms,
                            "batch_size_used": len(group),
                            "model_tag": "qwen4_v4" if args.adapter else "qwen4_base",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                completed += 1
                total_out_toks += out_toks
                batch_out_toks += out_toks
            fout.flush()
            del inputs, gen_ids
            if args.smoke_peak_load:
                cur_vram = torch.cuda.max_memory_allocated() / (1024**3) if torch.cuda.is_available() else 0.0
                print(
                    f"[BatchDiag] bs={len(group)} imgs={len(pil_images)} in_len={in_len} "
                    f"out_toks={batch_out_toks} max_new={batch_max_new} lat={lat_ms/1000:.1f}s "
                    f"tok/s={batch_out_toks/max(0.1, lat_ms/1000):.1f} peak_vram={cur_vram:.2f}GiB",
                    flush=True,
                )
        except Exception as exc:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            if len(group) > 1:
                mid = len(group) // 2
                print(
                    f"[BatchHalve] batch of {len(group)} failed ({str(exc)[:140]}); halving into {mid} + {len(group) - mid}",
                    file=sys.stderr,
                    flush=True,
                )
                for im in pil_images:
                    try:
                        im.close()
                    except Exception:
                        pass
                pil_images.clear()
                _run_group(group[:mid], fout)
                _run_group(group[mid:], fout)
                return
            errors += 1
            print(f"[Error] {group[0].get('turn_key')}: {exc}", file=sys.stderr, flush=True)
        finally:
            for im in pil_images:
                try:
                    im.close()
                except Exception:
                    pass

    processed_so_far = 0
    with args.output.open("a", encoding="utf-8") as fout:
        for b_idx, group in enumerate(batches, 1):
            elapsed_m = (time.monotonic() - t0) / 60.0
            if elapsed_m >= args.deadline_min:
                print(f"[Deadline] Reached {elapsed_m:.1f}m >= {args.deadline_min}m; stopping cleanly.", flush=True)
                _write_report("deadline_reached")
                return 0

            _run_group(group, fout)
            processed_so_far += len(group)

            _write_report("running")
            work_s = max(0.1, time.monotonic() - t_work)
            rate_pm = (completed / work_s) * 60.0
            rem = max(0, len(pending) - completed - errors)
            eta_m = (rem / rate_pm) if rate_pm > 0 else 0.0
            print(
                f"[Stage2] batch={b_idx}/{len(batches)} {processed_so_far}/{len(pending)} "
                f"ok={completed} err={errors} bs={len(group)} "
                f"tok/s={total_out_toks / work_s:.1f} rate={rate_pm:.1f}/min eta={eta_m:.1f}m "
                f"vram={torch.cuda.max_memory_allocated() / (1024**3) if torch.cuda.is_available() else 0.0:.1f}GiB",
                flush=True,
            )

    _write_report("completed")
    print(f"[Done] Stage 2 batch completed: ok={completed} err={errors}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
