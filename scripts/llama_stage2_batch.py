#!/usr/bin/env python3
"""High-Throughput Continuous-Batching Stage 2 Client for llama-server (Qwen4-35B-A3B + v4 LoRA + mmproj).

Drop-in compatible with `colab_stage2_batch.py`:
- Reads `stage2_batch_input.jsonl` and resumes seamlessly from existing `stage2_outputs.jsonl`
- Emits identical output JSONL schema and `stage2_outputs.report.json`
- Keeps all `N` llama-server continuous-batching slots 100% saturated (zero synchronous straggler stalls!)
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    text = (raw_text or "").strip()
    if not text:
        return ""
    m = THINK_WRAPPER_RE.match(text)
    if m:
        text = m.group(1).strip()
    elif "</think>" in text:
        before, _, after = text.partition("</think>")
        text = after.strip() if len(after.strip()) >= 80 else before.strip()
    text = LEADING_THINK_RE.sub("", text)
    text = TRAILING_THINK_RE.sub("", text)
    return text.strip()


def encode_image_data_url(path: Path) -> str:
    ext = path.suffix.lower()
    mime = "image/png" if ext == ".png" else "image/webp" if ext == ".webp" else "image/jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def build_openai_messages(row: dict[str, Any], images_dir: Path | None) -> list[dict[str, Any]]:
    sys_prompt = str(row.get("system_prompt") or "")
    usr_prompt = str(row.get("user_prompt") or "")
    img_parts: list[dict[str, Any]] = []
    if images_dir:
        for name in row.get("images") or []:
            cand = images_dir / str(name)
            if cand.exists():
                img_parts.append({"type": "image_url", "image_url": {"url": encode_image_data_url(cand)}})
    if img_parts:
        user_content: Any = img_parts + [{"type": "text", "text": usr_prompt}]
    else:
        user_content = usr_prompt
    return [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_content},
    ]


def call_llama_server(
    url: str,
    row: dict[str, Any],
    images_dir: Path | None,
    args: argparse.Namespace,
) -> dict[str, Any]:
    messages = build_openai_messages(row, images_dir)
    s1_chars = int(row.get("stage1_chars") or 0)
    max_toks = args.max_new_tokens
    if s1_chars > 0:
        max_toks = min(args.max_new_tokens, max(1536, int(s1_chars * 0.8) + 768))

    payload = {
        "model": args.model_name,
        "messages": messages,
        "max_tokens": max_toks,
        "temperature": args.temperature,
        "top_p": args.top_p,
        "top_k": args.top_k,
        "min_p": args.min_p,
        "repeat_penalty": 1.0,
        "cache_prompt": True,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    body = json.dumps(payload).encode("utf-8")
    last_err: Exception | None = None
    for retry in range(3):
        t0 = time.monotonic()
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=args.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            lat_ms = int((time.monotonic() - t0) * 1000)
            choices = data.get("choices") or []
            msg = (choices[0].get("message") or {}) if choices else {}
            content = str(msg.get("content") or "")
            # If server placed output inside reasoning_content despite enable_thinking=False, fall back gracefully
            if not content.strip() and msg.get("reasoning_content"):
                content = str(msg.get("reasoning_content") or "")
            cleaned = clean_generated_thinking(content)
            usage = data.get("usage") or {}
            in_toks = int(usage.get("prompt_tokens") or 0)
            out_toks = max(1, int(usage.get("completion_tokens") or max(1, len(cleaned) // 4)))
            return {
                "turn_key": str(row["turn_key"]),
                "session_id": str(row.get("session_id") or ""),
                "msg_index": int(row.get("msg_index", 0)),
                "attempt": int(row.get("attempt", args.attempt)),
                "base_think": cleaned,
                "finish_reason": str(choices[0].get("finish_reason") or "") if choices else "",  # "length": cut at max_tokens
                "input_tokens": in_toks,
                "output_tokens": out_toks,
                "latency_ms": lat_ms,
                "batch_size_used": int(args.concurrency),
                "model_tag": args.model_tag,
            }
        except Exception as exc:
            last_err = exc
            time.sleep(min(5.0, 1.5 * (retry + 1)))
    raise RuntimeError(f"llama-server failed after 3 attempts: {last_err}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Concurrent llama-server Stage 2 Batch Runner")
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--images-dir", type=Path, default=None)
    ap.add_argument("--server-url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--server-urls", default=None, help="Comma-separated list of llama-server URLs for multi-GPU sharding")
    ap.add_argument("--model-name", default="qwen4-v4")
    ap.add_argument("--model-tag", default="qwen4_v4")
    ap.add_argument("--attempt", type=int, default=1)
    ap.add_argument("--concurrency", type=int, default=24)
    ap.add_argument("--max-new-tokens", type=int, default=4096)
    ap.add_argument("--temperature", type=float, default=0.75)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--min-p", type=float, default=0.01)
    ap.add_argument("--timeout-s", type=float, default=600.0)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--smoke-peak-load", action="store_true")
    ap.add_argument("--deadline-min", type=float, default=240.0)
    ap.add_argument("--report", type=Path, default=None)
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    all_rows = load_jsonl(args.input)
    done_keys = load_done_keys(args.output)
    pending: list[dict[str, Any]] = []
    for row in all_rows:
        tk = str(row["turn_key"])
        att = int(row.get("attempt", args.attempt))
        if (tk, att) not in done_keys:
            pending.append({**row, "attempt": att})

    if args.smoke_peak_load:
        pending.sort(key=lambda r: (len(r.get("images") or []), len(str(r.get("user_prompt") or ""))), reverse=True)
    else:
        # Order by session_id + msg_index so llama-server prompt-prefix cache gets maximum KV cache hits!
        pending.sort(key=lambda r: (str(r.get("session_id") or ""), int(r.get("msg_index", 0))))

    if args.limit is not None and args.limit > 0:
        pending = pending[: args.limit]

    report_path = args.report or args.output.with_suffix(".report.json")
    if not pending:
        print(json.dumps({"status": "already_complete", "done": len(done_keys)}))
        return 0

    urls = [u.strip() for u in (args.server_urls or args.server_url).split(",") if u.strip()]
    print(
        f"[LlamaStage2] starting pending={len(pending)} already_done={len(done_keys)} "
        f"concurrency={args.concurrency} servers={len(urls)} urls={urls}",
        flush=True,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    lock = threading.Lock()
    completed = 0
    errors = 0
    total_out_toks = 0
    total_in_toks = 0
    stop_event = threading.Event()

    def _write_report(status: str) -> None:
        elapsed_s = max(0.1, time.monotonic() - t0)
        tps = round(total_out_toks / elapsed_s, 1)
        rate_pm = (completed / elapsed_s) * 60.0
        rem = max(0, len(pending) - completed - errors)
        eta_m = round(rem / rate_pm, 1) if rate_pm > 0 else 0.0
        rep = {
            "status": status,
            "backend": "llama-server-cuda",
            "model": args.model_name,
            "concurrency": args.concurrency,
            "completed_this_run": completed,
            "total_done": len(done_keys) + completed,
            "pending_total": len(pending),
            "errors": errors,
            "input_tokens": total_in_toks,
            "output_tokens": total_out_toks,
            "tok_per_s": tps,
            "turns_per_min": round(rate_pm, 2),
            "eta_min": eta_m,
            "elapsed_min": round(elapsed_s / 60.0, 2),
        }
        report_path.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")

    import queue

    # Group by session_id (turns ordered by msg_index) and process largest sessions first.
    # Each worker pulls one whole session at a time so llama-server gets maximum KV prefix-cache reuse
    # across consecutive turns without a single giant session creating a tail straggler at the end.
    session_buckets: dict[str, list[dict[str, Any]]] = {}
    for r in pending:
        sid = str(r.get("session_id") or r["turn_key"])
        session_buckets.setdefault(sid, []).append(r)
    session_lists: list[list[dict[str, Any]]] = []
    for turns in session_buckets.values():
        ordered = sorted(turns, key=lambda x: int(x.get("msg_index", 0)))
        if len(ordered) > 12:
            for i in range(0, len(ordered), 10):
                session_lists.append(ordered[i : i + 10])
        else:
            session_lists.append(ordered)
    session_lists.sort(key=len, reverse=True)

    work_q: queue.Queue[list[dict[str, Any]]] = queue.Queue()
    for sess in session_lists:
        work_q.put(sess)

    with args.output.open("a", encoding="utf-8") as fout:
        def _session_worker(worker_idx: int) -> None:
            nonlocal completed, errors, total_out_toks, total_in_toks
            my_url = urls[worker_idx % len(urls)]
            while not stop_event.is_set():
                try:
                    sess_rows = work_q.get_nowait()
                except queue.Empty:
                    return
                for row in sess_rows:
                    if stop_event.is_set() or (time.monotonic() - t0) / 60.0 >= args.deadline_min:
                        stop_event.set()
                        break
                    try:
                        res = call_llama_server(my_url, row, args.images_dir, args)
                        with lock:
                            fout.write(json.dumps(res, ensure_ascii=False) + "\n")
                            fout.flush()
                            completed += 1
                            total_out_toks += int(res.get("output_tokens") or 0)
                            total_in_toks += int(res.get("input_tokens") or 0)
                            done_now = completed + errors
                            if done_now % 20 == 0 or done_now == len(pending):
                                _write_report("running")
                                el_s = max(0.1, time.monotonic() - t0)
                                rate_pm = (completed / el_s) * 60.0
                                rem = max(0, len(pending) - done_now)
                                eta_m = (rem / rate_pm) if rate_pm > 0 else 0.0
                                print(
                                    f"[LlamaStage2] {done_now}/{len(pending)} (total={len(done_keys)+completed}) "
                                    f"ok={completed} err={errors} tok/s={total_out_toks/el_s:.1f} "
                                    f"rate={rate_pm:.1f}/min eta={eta_m:.1f}m",
                                    flush=True,
                                )
                    except Exception as exc:
                        with lock:
                            errors += 1
                            print(f"[Error] {row.get('turn_key')}: {exc}", file=sys.stderr, flush=True)

        n_workers = max(1, min(int(args.concurrency), len(session_lists)))
        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            futs = [ex.submit(_session_worker, wi) for wi in range(n_workers)]
            for fut in as_completed(futs):
                fut.result()

    final_status = "deadline_reached" if stop_event.is_set() else "completed"
    _write_report(final_status)
    print(f"[Done] {final_status}: ok={completed} err={errors}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
