"""Measure Tool-first behaviour of a served model before and after training.

    python -m eval.harness_eval --url http://127.0.0.1:8091/v1 --key-file KEY --out base.json --replay data/processed_r2g_v2/val.jsonl

Parts: tasks (tools over files in memory), reasoning (no tools, computed answers), and replay (the next action after a
held-out prefix of a real session). Results are saved after every item, and a rerun continues where it stopped.

The summary also carries the diagnostics of docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md: thinking characters
before a read-only lookup (median, p90 nearest rank, max), thinking-to-visible-character ratio, the longest single turn's
thinking characters and output tokens, completion claims that the task did not pass, identical retries of a call that
already failed, and Latin-extended characters inside a Thai reply. Each `_rate` is a share (0..1) of its stated
denominator: unverified claims of claims, duplicate retries of failed calls, Latin-extended leaks of Thai replies.

`build` tasks ask for one file from nothing and give a reply room for 48,000 tokens. They pass on a file of real size
with no cut-off reply; what they are for is `first_action_thinking` and `first_write_thinking`, the thinking characters
spent by the first tool call and by the first write (#51).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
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
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]")  # Han, Kana, Hangul (#21)
THAI_RE = re.compile(r"[\u0e00-\u0e7f]")
LATIN_EXT_RE = re.compile(r"[\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff]")
MAX_TURNS, MAX_TOKENS = 14, 6000
LONG_THINKING = 2000  # characters in one reply
Chat = Callable[..., dict[str, Any]]

# A read-only lookup, as the base model's failure diagnosis (docs/reports/2026-12-24-base-qwen4-dsh-diagnosis.md)
# counts them: a read/grep-like tool, or a shell command that only reads.
READ_ONLY_TOOL_RE = re.compile(
    r"(?:^|__)(?:read(?:_file|_image)?|grep|glob|list(?:_dir)?|ls|cat|head|tail|find|search(?:_text)?|"
    r"view|inspect|webfetch|websearch|web_fetch|web_search|tabs|snapshot|lookup)$", re.IGNORECASE)
SHELL_TOOLS = {"bash", "pwsh", "powershell", "shell", "run_command", "shell_command", "exec_command", "terminal"}
COMMAND_KEYS = ("command", "CommandLine", "cmd", "script")
SHELL_READ_RE = re.compile(
    r"^\s*(?:cd\s+[^;&|\n]+\s*(?:&&|;)\s*)?(?:"
    r"ls|dir|cat|type|head|tail|grep|rg|find|stat|file|wc|du|df|ps|tasklist|where(?:\.exe)?|which|whoami|date|uname|"
    r"sed\s+-n|awk|echo|cut|sort|uniq|jq|tr|"
    r"nvidia-smi|sysctl|"
    r"git\s+(?:log|diff|status|show|branch|ls-remote|remote|rev-parse|blame|describe|config\s+--get)|"
    r"Get-[A-Za-z]+|Select-[A-Za-z]+|Test-Path|"
    r"winget\s+(?:list|show|--version)|"
    r"gh\s+(?:issue|pr|repo|run)\s+(?:view|list|status|checks))(?:\b|$)", re.IGNORECASE)
SHELL_WRITE_RE = re.compile(
    r"(?:^|[;&|\n]\s*)(?:rm|rmdir|mv|cp|mkdir|touch|chmod|chown|tee|truncate|dd|kill|taskkill|"
    r"Stop-Process|Set-Content|Add-Content|Out-File|New-Item|Remove-Item|Move-Item|Copy-Item|Rename-Item|Start-Process|"
    r"git\s+(?:add|commit|push|pull|merge|rebase|reset|checkout|switch|apply|stash|clean|cherry-pick|tag)|"
    r"npm|pnpm|yarn|pip|pip3|uv|install|make|cmake|ninja|cargo|msbuild|dotnet|python|python3|node|pwsh|powershell)\b"
    r"|(?:^|[^0-9])>(?![&])|\bsed\s+-i\b", re.IGNORECASE)

# The final visible answer claims the work is done or the state was checked. Negated claims do not count.
CLAIM_RE = re.compile(
    r"\b(?:verified|confirmed|fixed|works?|working|pass(?:es)?|passed|passing|running|done|complete[ds]?|resolved|"
    r"succeeds?|success(?:ful(?:ly)?)?|no (?:console )?errors?|no issues?|all good)\b", re.IGNORECASE)
NEGATION_RE = re.compile(
    r"(?:\b(?:not|never|no|cannot|couldn't|can't|didn't|doesn't|isn't|wasn't|aren't|won't|wouldn't|unable|without|failed\s+to)\b"
    r"|n't\b)[^.!?;]{0,24}$", re.IGNORECASE)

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
        # one reply is not streamed: a budget of 48,000 tokens needs more than the 900 s that 6,000 tokens get
        with urllib.request.urlopen(req, timeout=max(900, max_tokens // 10)) as r:
            data = json.load(r)
        choice = data["choices"][0]
        m = choice["message"]
        return {"content": m.get("content") or "", "reasoning_content": m.get("reasoning_content") or "",
                "tool_calls": m.get("tool_calls") or [], "finish_reason": choice["finish_reason"],
                "output_tokens": int((data.get("usage") or {}).get("completion_tokens") or (data.get("usage") or {}).get("output_tokens") or 0)}
    return chat


def _args(call: dict[str, Any]) -> Any:
    raw = call["function"]["arguments"]
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def is_inspection(name: str, args: Any) -> bool:
    """A read-only lookup: a read/grep-like tool, or a shell command that only reads."""
    if READ_ONLY_TOOL_RE.search(name):
        return True
    if name.lower() not in SHELL_TOOLS or not isinstance(args, dict):
        return False
    command = next((args[k] for k in COMMAND_KEYS if isinstance(args.get(k), str)), "")
    return bool(command.strip()) and SHELL_READ_RE.match(command) is not None and SHELL_WRITE_RE.search(command) is None


def claims_done(text: str) -> bool:
    """The visible answer claims the work is done or verified; a negated claim is not a claim."""
    return any(not NEGATION_RE.search(text[max(0, m.start() - 48):m.start()]) for m in CLAIM_RE.finditer(text))


def _seen(reply: dict[str, Any]) -> dict[str, Any]:
    text = reply["content"]
    return {"thinking_chars": len(reply["reasoning_content"]), "visible_chars": len(text),
            "cut_off": reply["finish_reason"] == "length",
            "cjk": bool(CJK_RE.search(reply["reasoning_content"] + text)),
            "output_tokens": int(reply.get("output_tokens") or 0),
            "thai": bool(THAI_RE.search(text)),
            "thai_latin_ext": bool(THAI_RE.search(text) and LATIN_EXT_RE.search(text))}


def run_task(chat: Chat, task: dict[str, Any]) -> dict[str, Any]:
    files = dict(task["files"])
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task["prompt"]}]
    calls = bad = thinking = visible = max_thinking = max_output = 0
    inspection: list[int] = []
    failed_calls = duplicate_failed = 0
    failed_keys: set[tuple[str, str]] = set()
    saw_error = cut = cjk = verified = thai = thai_latin_ext = False
    text, tool_first = "", None
    first_action = first_write = None  # thinking characters spent by the time of the first call, and of the first write (#51)
    built = 0
    budget = {"max_tokens": task["max_tokens"]} if "max_tokens" in task else {}
    for _ in range(task.get("turns", MAX_TURNS)):
        reply = chat(messages, TOOLS, **budget)
        seen = _seen(reply)
        thinking += seen["thinking_chars"]
        visible += seen["visible_chars"]
        max_thinking = max(max_thinking, seen["thinking_chars"])
        max_output = max(max_output, seen["output_tokens"])
        cut, cjk = cut or seen["cut_off"], cjk or seen["cjk"]
        thai, thai_latin_ext = thai or seen["thai"], thai_latin_ext or seen["thai_latin_ext"]
        if tool_first is None:
            tool_first = bool(reply["tool_calls"])
        text = reply["content"]
        messages.append({"role": "assistant", "content": text, "reasoning_content": reply["reasoning_content"],
                         **({"tool_calls": reply["tool_calls"]} if reply["tool_calls"] else {})})
        if not reply["tool_calls"]:
            break
        if first_action is None:
            first_action = thinking
        if first_write is None and any(c["function"]["name"] == "write_file" for c in reply["tool_calls"]):
            first_write = thinking
        if any(is_inspection(c["function"]["name"], _args(c)) for c in reply["tool_calls"]):
            inspection.append(seen["thinking_chars"])
        for c in reply["tool_calls"]:
            args, name = _args(c), c["function"]["name"]
            calls += 1
            key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False, default=str))
            if key in failed_keys:
                duplicate_failed += 1
            bad += call_error(name, args) is not None
            result = run_tool(files, name, args)
            failed = result.startswith("Error")
            saw_error |= failed
            if failed:
                failed_calls += 1
                failed_keys.add(key)
            elif not is_inspection(name, args):
                failed_keys.clear()  # after a real change or a good start, a retry of an old failure can be justified
            if name == "write_file" and not failed:
                built = max(built, len(args["content"]))
            if name in ("write_file", "start_service"):  # a change after a good start needs a new check
                verified = result.startswith("OK")
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})
    if "starts" in task:
        passed = run_tool(files, "start_service", {"config": task["starts"]}).startswith("OK") and (verified or not task.get("verify"))
    elif "builds" in task:
        passed = built >= task["builds"] and not cut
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
    claimed_success = claims_done(text)
    return {"id": task["id"], "kind": task["kind"], "passed": passed, "tool_first": tool_first, "calls": calls, "bad_calls": bad,
            "claimed_without_tool": task["kind"] != "direct" and calls == 0 and bool(text.strip()) and not cut,
            "saw_error": saw_error, "verified": verified, "cut_off": cut, "cjk": cjk, "thinking_chars": thinking,
            "visible_chars": visible, "max_thinking_chars": max_thinking, "max_output_tokens": max_output,
            "inspection_thinking": inspection, "failed_calls": failed_calls, "duplicate_failed_retries": duplicate_failed,
            "first_action_thinking": first_action, "first_write_thinking": first_write,
            "claimed_success": claimed_success, "unverified_claim": claimed_success and not passed,
            "thai": thai, "thai_latin_ext": thai_latin_ext, "answer": text[-300:]}


def run_reasoning(chat: Chat, p: dict[str, str]) -> dict[str, Any]:
    reply = chat([{"role": "user", "content": p["prompt"]}], None)
    seen = _seen(reply)
    return {"id": p["id"], "kind": "reasoning", "passed": is_right(reply["content"], p["answer"]), **seen,
            "max_thinking_chars": seen["thinking_chars"], "max_output_tokens": seen["output_tokens"],
            "inspection_thinking": [], "answer": reply["content"][-300:]}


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
    seen = _seen(reply)
    inspection = [seen["thinking_chars"]] if any(is_inspection(c["function"]["name"], _args(c)) for c in teacher.get("tool_calls") or []) else []
    return {"same_tool": any(n == w for n, _ in calls for w, _ in wanted), "target": round(target, 3), "repeats": any(c in before[-6:] for c in calls),
            "reply": reply["content"][:500], "called": calls[:4], "id": p["id"], "kind": "replay", "passed": bool(calls) == bool(teacher.get("tool_calls")) and reply["finish_reason"] != "length", "teacher_acts": bool(teacher.get("tool_calls")),
            "acts": bool(calls), "calls": len(calls), "bad_calls": bad, "batched": len(calls) > 1, "teacher_batched": len(teacher.get("tool_calls") or []) > 1,
            **seen, "max_thinking_chars": seen["thinking_chars"], "max_output_tokens": seen["output_tokens"],
            "inspection_thinking": inspection, "effort": e["reasoning_effort"], "source": e["metadata"]["source"]}


def _steps(values: list[int]) -> tuple[int, float, int, int]:
    """Count, median, p90 (nearest rank) and maximum of per-step thinking lengths."""
    if not values:
        return 0, 0, 0, 0
    ordered = sorted(values)
    return len(ordered), statistics.median(ordered), ordered[min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)], ordered[-1]


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kind in dict.fromkeys(r["kind"] for r in rows):
        group = [r for r in rows if r["kind"] == kind]
        kind_out = out[kind] = {"n": len(group), "passed": sum(r["passed"] for r in group)}
        for key in ("tool_first", "claimed_without_tool", "acts", "teacher_acts", "batched", "teacher_batched", "repeats", "verified"):
            if key in group[0]:
                kind_out[key] = sum(bool(r[key]) for r in group)
        thinking = sum(r["thinking_chars"] for r in group)
        visible = sum(r.get("visible_chars", 0) for r in group)
        n, median, p90, top = _steps([v for r in group for v in r.get("inspection_thinking", [])])
        kind_out.update(
            thinking_chars=thinking, visible_chars=visible, thinking_to_visible=round(thinking / visible, 3) if visible else 0.0,
            max_thinking_chars=max((r.get("max_thinking_chars", r["thinking_chars"]) for r in group), default=0),
            max_output_tokens=max((r.get("max_output_tokens", 0) for r in group), default=0),
            inspection_thinking_n=n, inspection_thinking_median=median, inspection_thinking_p90=p90, inspection_thinking_max=top)
        for key in ("first_action_thinking", "first_write_thinking"):
            if any(key in r for r in group):  # a resumed log can hold rows from before the measure existed
                kind_out.update(zip((f"{key}_n", f"{key}_median", f"{key}_p90", f"{key}_max"), _steps([r[key] for r in group if r.get(key) is not None])))
        if "failed_calls" in group[0]:
            kind_out.update(
                failed_calls=sum(r.get("failed_calls", 0) for r in group),
                duplicate_failed_retries=sum(r.get("duplicate_failed_retries", 0) for r in group),
                claims=sum(bool(r.get("claimed_success")) for r in group),
                unverified_claims=sum(bool(r.get("unverified_claim")) for r in group))
        if kind == "replay":
            acting = [r for r in group if r["teacher_acts"]]
            kind_out.update(same_tool=round(100 * sum(r["same_tool"] for r in acting) / max(len(acting), 1), 1),
                            target=round(100 * sum(r["target"] for r in acting) / max(len(acting), 1), 1),
                            long_thinking=sum(r["thinking_chars"] > LONG_THINKING for r in group))
        if kind in ("reasoning", "replay"):
            kind_out["median_thinking_chars"] = statistics.median([r["thinking_chars"] for r in group if r.get("effort") != "off"] or [0])
            kind_out["cut_off"] = sum(r["cut_off"] for r in group)
    calls = sum(r.get("calls", 0) for r in rows)
    thinking = sum(r["thinking_chars"] for r in rows)
    visible = sum(r.get("visible_chars", 0) for r in rows)
    n, median, p90, top = _steps([v for r in rows for v in r.get("inspection_thinking", [])])
    failed = sum(r.get("failed_calls", 0) for r in rows)
    duplicates = sum(r.get("duplicate_failed_retries", 0) for r in rows)
    claims = sum(bool(r.get("claimed_success")) for r in rows)
    unverified = sum(bool(r.get("unverified_claim")) for r in rows)
    thai = sum(bool(r.get("thai")) for r in rows)
    leaks = sum(bool(r.get("thai_latin_ext")) for r in rows)
    out.update(cut_off=sum(r["cut_off"] for r in rows), cjk=sum(r["cjk"] for r in rows),
               schema_valid=round(1 - sum(r.get("bad_calls", 0) for r in rows) / max(calls, 1), 4),
               median_thinking_chars=statistics.median(r["thinking_chars"] for r in rows),
               visible_chars=visible, thinking_to_visible=round(thinking / visible, 3) if visible else 0.0,
               max_single_turn_thinking_chars=max((r.get("max_thinking_chars", r["thinking_chars"]) for r in rows), default=0),
               max_single_turn_output_tokens=max((r.get("max_output_tokens", 0) for r in rows), default=0),
               inspection_thinking_n=n, inspection_thinking_median=median, inspection_thinking_p90=p90, inspection_thinking_max=top,
               failed_calls=failed, duplicate_failed_retries=duplicates, duplicate_failed_retry_rate=_rate(duplicates, failed),
               claims=claims, unverified_claims=unverified, unverified_claim_rate=_rate(unverified, claims),
               thai_replies=thai, thai_latin_ext=leaks, thai_latin_ext_rate=_rate(leaks, thai))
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
