"""Measure Tool-first behaviour of a served model before and after training.

    python -m eval.harness_eval --url http://127.0.0.1:8091/v1 --key-file KEY --out base.json --replay data/processed/val.jsonl

Parts: tasks (tools over files in memory), reasoning (no tools, computed answers), and replay (the next action after a
held-out prefix of a real session). Results are saved after every item, and a rerun continues where it stopped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import statistics
import time
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from eval.reasoning import EVAL, is_right, problems
from eval.tasks import NONE_RE, TOOLS, build_tasks, call_error, run_tool

SYSTEM = "You are a coding agent working in a project directory. Use the tools to inspect and change it."
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
MAX_TURNS, MAX_TOKENS = 14, 6000
LONG_THINKING = 2000  # characters in one reply
Chat = Callable[..., dict[str, Any]]


REAL_USE = {"temperature": 1.0, "top_p": 0.95, "top_k": 20}  # what the server uses when a client sends no sampling


def client(url: str, key: str, seed: int | None = None) -> Chat:
    """Greedy without a seed; with one, the sampling of real use."""
    sampling = {"temperature": 0} if seed is None else REAL_USE | {"seed": seed}

    def chat(messages: list[dict], tools: list[dict] | None, effort: str = "high", max_tokens: int = MAX_TOKENS) -> dict[str, Any]:
        body = {"model": "local", "messages": messages, **sampling, "max_tokens": max_tokens, "reasoning_effort": effort}
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=900) as r:
            choice = json.load(r)["choices"][0]
        m = choice["message"]
        return {"content": m.get("content") or "", "reasoning_content": m.get("reasoning_content") or "",
                "tool_calls": m.get("tool_calls") or [], "finish_reason": choice["finish_reason"]}
    return chat


def _args(call: dict[str, Any]) -> Any:
    try:
        return json.loads(call["function"]["arguments"])
    except (json.JSONDecodeError, TypeError):
        return None


def _seen(reply: dict[str, Any]) -> dict[str, Any]:
    return {"thinking_chars": len(reply["reasoning_content"]), "cut_off": reply["finish_reason"] == "length",
            "cjk": bool(CJK_RE.search(reply["reasoning_content"] + reply["content"]))}


def run_task(chat: Chat, task: dict[str, Any]) -> dict[str, Any]:
    files = dict(task["files"])
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task["prompt"]}]
    calls = bad = thinking = 0
    saw_error = cut = cjk = verified = False
    text, tool_first = "", None
    for _ in range(task.get("turns", MAX_TURNS)):
        reply = chat(messages, TOOLS)
        seen = _seen(reply)
        thinking += seen["thinking_chars"]
        cut, cjk = cut or seen["cut_off"], cjk or seen["cjk"]
        if tool_first is None:
            tool_first = bool(reply["tool_calls"])
        text = reply["content"]
        messages.append({"role": "assistant", "content": text, "reasoning_content": reply["reasoning_content"],
                         **({"tool_calls": reply["tool_calls"]} if reply["tool_calls"] else {})})
        if not reply["tool_calls"]:
            break
        for c in reply["tool_calls"]:
            args, name = _args(c), c["function"]["name"]
            calls += 1
            bad += call_error(name, args) is not None
            result = run_tool(files, name, args)
            saw_error |= result.startswith("Error")
            if name in ("write_file", "start_service"):  # a change after a good start needs a new check
                verified = result.startswith("OK")
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})
    if "starts" in task:
        passed = run_tool(files, "start_service", {"config": task["starts"]}).startswith("OK") and (verified or not task.get("verify"))
    elif task.get("absent"):
        passed = NONE_RE.search(text) is not None
    elif task["answer"].startswith("="):
        passed = text.strip(" *`.\n") == task["answer"][1:]
    else:
        passed = task["answer"].lower() in re.sub(r"(?<=\d),(?=\d{3})", "", text).lower()
    if task["kind"] == "direct":
        passed = passed and calls == 0
    elif calls == 0:
        passed = False
    return {"id": task["id"], "kind": task["kind"], "passed": passed, "tool_first": tool_first, "calls": calls, "bad_calls": bad,
            "claimed_without_tool": task["kind"] != "direct" and calls == 0 and bool(text.strip()) and not cut,
            "saw_error": saw_error, "verified": verified, "cut_off": cut, "cjk": cjk, "thinking_chars": thinking, "answer": text[-300:]}


def run_reasoning(chat: Chat, p: dict[str, str]) -> dict[str, Any]:
    reply = chat([{"role": "user", "content": p["prompt"]}], None)
    return {"id": p["id"], "kind": "reasoning", "passed": is_right(reply["content"], p["answer"]), **_seen(reply), "answer": reply["content"][-300:]}


def replay_points(path: Path, per_example: int = 3, seed: int = 7) -> list[dict[str, Any]]:
    """Some trained turns of each held-out example."""
    rng, points = random.Random(seed), []
    for e in map(json.loads, path.open(encoding="utf-8")):
        turns = [i for i, m in enumerate(e["messages"]) if m.get("train")]
        for turn in rng.sample(turns, min(per_example, len(turns))) if e["tools"] else []:
            key = hashlib.sha256(json.dumps([e["messages"], turn], sort_keys=True).encode()).hexdigest()[:12]
            points.append({"id": f"replay-{key}", "example": e, "turn": turn})
    rng.shuffle(points)
    return points


def _words(args: Any) -> Counter:
    return Counter(re.findall(r"\w+", json.dumps(args, ensure_ascii=False)))


def _overlap(a: Counter, b: Counter) -> float:
    return 2 * sum((a & b).values()) / max(sum(a.values()) + sum(b.values()), 1)


def run_replay(chat: Chat, p: dict[str, Any]) -> dict[str, Any]:
    e, teacher = p["example"], p["example"]["messages"][p["turn"]]
    history = []
    for m in e["messages"][: p["turn"]]:
        m = {k: v for k, v in m.items() if k != "train"}
        if m.get("tool_calls"):
            m["tool_calls"] = [{**c, "function": {**c["function"], "arguments": json.dumps(c["function"]["arguments"], ensure_ascii=False)}} for c in m["tool_calls"]]
        history.append(m)
    reply = chat(history, e["tools"], effort=e["reasoning_effort"], max_tokens=3000)
    known = {t["function"]["name"]: set(t["function"]["parameters"]["properties"]) for t in e["tools"]}
    calls = [(c["function"]["name"], _args(c)) for c in reply["tool_calls"]]
    bad = sum(not isinstance(a, dict) or n not in known or not set(a) <= known[n] for n, a in calls)
    wanted = [(c["function"]["name"], c["function"]["arguments"]) for c in teacher.get("tool_calls") or []]
    before = [(c["function"]["name"], c["function"]["arguments"]) for m in e["messages"][: p["turn"]] for c in m.get("tool_calls") or []]
    target = max((_overlap(_words(a), _words(b)) for n, a in calls for w, b in wanted if n == w), default=0.0)
    return {"same_tool": any(n == w for n, _ in calls for w, _ in wanted), "target": round(target, 3), "repeats": any(c in before[-6:] for c in calls),
            "reply": reply["content"][:500], "called": calls[:4], "id": p["id"], "kind": "replay", "passed": bool(calls) == bool(teacher.get("tool_calls")) and reply["finish_reason"] != "length", "teacher_acts": bool(teacher.get("tool_calls")),
            "acts": bool(calls), "calls": len(calls), "bad_calls": bad, "batched": len(calls) > 1, "teacher_batched": len(teacher.get("tool_calls") or []) > 1,
            **_seen(reply), "effort": e["reasoning_effort"], "source": e["metadata"]["source"]}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kind in dict.fromkeys(r["kind"] for r in rows):
        group = [r for r in rows if r["kind"] == kind]
        out[kind] = {"n": len(group), "passed": sum(r["passed"] for r in group)}
        for key in ("tool_first", "claimed_without_tool", "acts", "teacher_acts", "batched", "teacher_batched", "repeats", "verified"):
            if key in group[0]:
                out[kind][key] = sum(bool(r[key]) for r in group)
        out[kind]["thinking_chars"] = sum(r["thinking_chars"] for r in group)
        if kind == "replay":
            acting = [r for r in group if r["teacher_acts"]]
            out[kind].update(same_tool=round(100 * sum(r["same_tool"] for r in acting) / max(len(acting), 1), 1),
                             target=round(100 * sum(r["target"] for r in acting) / max(len(acting), 1), 1),
                             long_thinking=sum(r["thinking_chars"] > LONG_THINKING for r in group))
        if kind in ("reasoning", "replay"):
            out[kind]["median_thinking_chars"] = statistics.median([r["thinking_chars"] for r in group if r.get("effort") != "off"] or [0])
            out[kind]["cut_off"] = sum(r["cut_off"] for r in group)
    calls = sum(r.get("calls", 0) for r in rows)
    out.update(cut_off=sum(r["cut_off"] for r in rows), cjk=sum(r["cjk"] for r in rows),
               schema_valid=round(1 - sum(r.get("bad_calls", 0) for r in rows) / max(calls, 1), 4),
               median_thinking_chars=statistics.median(r["thinking_chars"] for r in rows))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--key-file", type=Path, required=True, help="JSON config that holds api_key; the key is never printed")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--replay", type=Path)
    ap.add_argument("--seed", type=int, help="measure with the sampling of real use instead of temperature 0")
    args = ap.parse_args()
    chat = client(args.url.rstrip("/"), json.loads(args.key_file.read_text(encoding="utf-8"))["api_key"], args.seed)
    jobs = [(run_replay, p) for p in replay_points(args.replay)] if args.replay else []
    jobs += [(run_task, t) for t in build_tasks()] + [(run_reasoning, p) for p in problems(EVAL, 8, seed=2026)]
    log = args.out.with_suffix(".jsonl")
    rows = [json.loads(line) for line in log.open(encoding="utf-8")] if log.exists() else []
    done = {r["id"] for r in rows}
    with log.open("a", encoding="utf-8") as f:
        for run, item in jobs:
            if item["id"] in done:
                continue
            t0 = time.time()
            row = run(chat, item) | {"seconds": round(time.time() - t0, 1)}
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(row["id"], "pass" if row["passed"] else "FAIL", row["seconds"], "s", row["thinking_chars"], "thinking chars", flush=True)
    args.out.write_text(json.dumps(summarize(rows), indent=1), encoding="utf-8")
    print(args.out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
