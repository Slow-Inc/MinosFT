#!/usr/bin/env python3
"""Turn normalized sessions into Qwen4 training examples (#13).

An example is a run of messages from a self-contained starting point: the start of a session, or a later user turn long
enough to stand alone. Windows never start in the middle of a task, because the model would then learn to act on tool
results it cannot see.

Each output line: {"messages", "tools", "reasoning_effort", "metadata"}. An assistant message carries `train`: false when
the log did not record its thinking, so that a gap in the log is not taught as a decision not to think.

    python scripts/03_filter_rebalance.py --tokenizer DIR data/interim/full_normalized.jsonl ...
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import random
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("redact_normalize", ROOT / "scripts" / "02_redact_normalize.py")
norm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(norm)
load_rules = norm.load_rules

CONTROL_RE = re.compile(r"<\|[a-z_]+\|>")
# A failure the tool reports, not the word "error" in a file it printed
FAILURE_RE = re.compile(
    r"^\s*(?:<tool_use_error>|(?:\w+)?(?:Error|Exception)\b\s*:|error(?:\[\w+\])?:|fatal:|Traceback \(most recent call last\)"
    r"|(?:Process |Command |The command failed with )?(?:exit(?:ed with)? code):? *[1-9]|FAILED\b)|command not found|is not recognized as",
    re.MULTILINE | re.IGNORECASE)
REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)  # Antigravity's wrapper
NOTICE_RE = re.compile(
    r"\s*(?:<(?:task-notification|system-reminder|local-command|command-|bash-|environment_context|recommended_plugins"
    r"|subagent_notification|hook_prompt|in-app-browser-context|turn_aborted)|This session is being continued|Another Claude session sent a message|Stop hook feedback|\[Request interrupted)")
# These run on JSON text, so a mail may stand right after an escape such as \n
PERSONAL_RES = ((re.compile(r"(?:(?<=\\n)|(?<=\\r)|(?<=\\t)|(?<![\\\w.+-]))(?!(?:git|no-?reply)@)[\w.+-]+@(?!example\.)(?:[\w-]+\.)+"
                            r"(?:com|org|net|edu|gov|io|dev|app|ai|co|me|info|th|jp|uk|de)(?![\w-])"), "<EMAIL>"),
                (re.compile(r"(?<![\w.-])0[689]\d-?\d{3}-?\d{4}(?![\w-]|\.\d)"), "080-000-0000"),
                (re.compile(r"(?<![A-Za-z0-9])DESKTOP-[A-Z0-9]{7}(?![A-Za-z0-9])", re.IGNORECASE), "<HOST>"))
HEADLINES_RE = re.compile(r"(?:\s*\*\*[^*\n]+\*\*\s*)+")  # Codex logs only the titles of its thinking
STAMP_RE = re.compile(r"(?:(?:Created|Completed) At: \S+\s*\n)+")  # Antigravity puts it above every tool result
BLOCK_JOIN_RE = re.compile(r"""['"]\}, \{'type': 'input_text', 'text': ['"]""")
# The redactor's path masks are not something a model should learn to type, so they become ordinary paths
ROOTS = ("C:/work", "D:/projects", "C:/dev", "E:/src")
PEOPLE = ("acme-labs", "northwind-dev", "kestrel-io", "bluefin-apps", "harborline", "tessera-hq")
JSON_TYPES = {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", dict: "object"}
Count = Callable[..., int]
Catalog = dict[str, dict[str, dict[str, Any]]]  # source -> tool -> parameter schemas
TEMPLATE_TAG_RE = re.compile(r"<(/?)(think|tool_call|tool_response)>")  # single special tokens in the Qwen4 tokenizer
LINE_NUMBER_RE = re.compile(r"^[ \t]*\d+(?::[ ]?|\t|→)", re.MULTILINE)  # what a read tool puts before each line
CUT = "\n...[TRUNCATED]...\n"
OLD_TEXT_KEYS = ("old_string", "old_str", "Target", "TargetContent")


def _pseudonyms(session: str, rules: dict[str, Any]) -> Callable[[str], str]:
    """Replace path masks and people's names, the same way throughout one session."""
    rng = random.Random(session)
    user, people = rng.choice(("dev", "sam", "alex", "kim")), rng.sample(PEOPLE, len(PEOPLE))
    names = sorted(rules["examples"].get("private_names", ()), key=len, reverse=True)
    lookup = {n.lower(): people[k % len(people)] for k, n in enumerate(names)}
    lookup |= {"<repo>": rng.choice(ROOTS), "<workspace>": f"C:/Users/{user}", "<user>": user}
    pattern = re.compile("|".join(["<REPO>", "<WORKSPACE>", "<USER>"]
                                  + [rf"(?:(?<![A-Za-z0-9])|(?<=\\[nrt])){re.escape(n)}(?![A-Za-z0-9])" for n in names]), re.IGNORECASE)
    return lambda text: pattern.sub(lambda m: lookup[m[0].lower()], text)


def _tool_text(text: str) -> str:
    """A tool's output without the packaging its harness adds."""
    if text.startswith("[{'type': 'input_text'"):
        try:
            text = "".join(block.get("text", "") for block in ast.literal_eval(text))
        except (ValueError, SyntaxError):  # cut in the middle by the normalizer
            text = BLOCK_JOIN_RE.sub("", text)[len("[{'type': 'input_text', 'text': '"):]
            text = text.replace("\\r", "").replace("\\n", "\n").replace("\\t", "\t").replace("\\'", "'")
    return STAMP_RE.sub("", text.replace("\r\n", "\n"), count=1).strip("\n") or "(no output)"


def _with_arguments(m: dict[str, Any]) -> dict[str, Any]:
    """The message with every call's arguments as an object, which is what the template needs."""
    if m.get("tool_calls"):
        calls = []
        for c in m["tool_calls"]:
            raw = args = c["function"]["arguments"]
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                pass
            if not isinstance(args, dict):
                args = {"input": raw}  # Codex sends exec and apply_patch input as plain text
            calls.append({**c, "function": {"name": c["function"]["name"], "arguments": args}})
        m = m | {"tool_calls": calls}
    return m


def _clean(m: dict[str, Any], source: str, rules: dict[str, Any], hide: Callable[[str], str], quoted: list[str]) -> dict[str, Any] | None:
    """One message in the form the Qwen4 template takes; None when it cannot be used. `quoted`: text that edits replace."""
    text = json.dumps(m, ensure_ascii=False)
    if CONTROL_RE.search(text):
        return None  # it would be tokenized as a real turn boundary
    text, tags = TEMPLATE_TAG_RE.subn(r"<\1\2 >", text)
    m = json.loads(hide(text))
    if tags and m["role"] == "assistant":
        m["failed"] = True  # its text is no longer what the teacher wrote
    if m["role"] == "user":
        m["content"] = _request(m["content"])
    thinking = m.get("reasoning_content") or ""
    if m["role"] == "assistant" and (HEADLINES_RE.fullmatch(thinking) or norm.should_drop_thai_prose(source, thinking, rules)):
        m["reasoning_content"] = ""
    if m["role"] == "tool":
        m["content"] = _tool_text(m["content"])
        limit = rules["examples"]["max_tool_result_chars"]
        cut = {"truncation": {**rules["truncation"], "max_tool_result_chars": limit,
                              "head_chars": limit // 2, "tail_chars": limit // 4}}
        m["content"] = _cut_around(m["content"], quoted, limit) or norm.truncate_tool_result(m["content"], cut)[0]
    return _with_arguments(m)


def _cut_around(text: str, quoted: list[str], limit: int) -> str | None:
    """A long result cut down to its ends and the lines that a later edit quotes; None when it is short or nothing is quoted."""
    if len(text) <= limit:
        return None
    plain, lines, spans, room = _plain(text), text.split("\n"), [], limit
    for old in quoted:
        at = plain.find(old)
        if at >= 0:
            first = plain.count("\n", 0, at)
            span = (max(0, first - 3), first + old.count("\n") + 4)
            size = len("\n".join(lines[slice(*span)]))
            if span not in spans and size <= room:
                spans.append(span)
                room -= size
    if not spans:
        return None
    return CUT.join([text[:limit // 4], *("\n".join(lines[slice(*span)]) for span in sorted(spans)), text[-limit // 8:]])


def _request(text: str) -> str:
    match = REQUEST_RE.search(text)
    return match[1] if match and match[1] else text  # an approval button sends an empty request


def _with_known_results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop tool results whose call is not there, and mark each call that its result reports as failed."""
    called, kept = set(), []
    broken = {m["tool_call_id"] for m in messages if _is_error(m)}
    for m in messages:
        called.update(c["id"] for c in m.get("tool_calls") or [])
        if m["role"] != "tool" or m["tool_call_id"] in called:
            failed = any(c["id"] in broken for c in m.get("tool_calls") or [])
            kept.append(m | {"failed": True} if failed else m)
    return kept


def _lead(messages: list[dict[str, Any]], anchor: int | None, i: int) -> list[dict[str, Any]] | None:
    """What a short request ("do it all") refers to: the last full request and the reply that came right before."""
    if anchor is None or i == 0 or messages[i - 1]["role"] != "assistant":
        return None
    reply = messages[i - 1]
    return None if reply.get("tool_calls") or not reply["content"] else [messages[anchor], reply]


def _one_turn_each(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join an announcement with the call that follows it: trained apart, the first would teach to announce and stop."""
    joined: list[dict[str, Any]] = []
    for m in messages:
        last = joined[-1] if joined else None
        if last and last["role"] == m["role"] == "assistant" and not last.get("tool_calls"):
            both = {key: "\n\n".join(x[key] for x in (last, m) if x.get(key)) for key in ("content", "reasoning_content")}
            joined[-1] = m | both
        else:
            joined.append(m)
    return joined


def _old_texts(value: Any) -> list[str]:
    """Every text that an edit call says is in the file now, also inside lists of edits."""
    if isinstance(value, dict):
        own = [v.replace("\r\n", "\n").strip() for k, v in value.items() if k in OLD_TEXT_KEYS and isinstance(v, str)]
        return [t for t in own if t] + [t for v in value.values() for t in _old_texts(v)]
    return [t for v in value for t in _old_texts(v)] if isinstance(value, list) else []


def _edited(m: dict[str, Any]) -> list[str]:
    return [t for c in _with_arguments(m).get("tool_calls") or [] for t in _old_texts(c["function"]["arguments"])]


def _strings(value: Any) -> list[str]:
    if isinstance(value, (dict, list)):
        return [t for v in (value.values() if isinstance(value, dict) else value) for t in _strings(v)]
    return [str(value)]


def _plain(text: str) -> str:
    return LINE_NUMBER_RE.sub("", text)


def _shown(m: dict[str, Any]) -> str:
    """All text that a message shows. A result counts with and without the line numbers of a read tool."""
    if m["role"] == "tool":
        text = _tool_text(m["content"])
        return f"{text}\n{_plain(text)}\n"
    args = [t for c in _with_arguments(m).get("tool_calls") or [] for t in _strings(c["function"]["arguments"])]
    return "\n".join([m["content"], *args, ""]).replace("\r\n", "\n")


def _mark_blind_edits(window: list[dict[str, Any]]) -> None:
    """An edit must quote text that the example has shown, or it teaches the model to make up file contents."""
    shown = ""
    for m in window:
        if any(old not in shown for old in _edited(m)):
            m["failed"] = True
        shown += _shown(m)


def _call_that_showed(old: str, messages: list[dict[str, Any]], shown: list[str]) -> tuple[int, list[dict[str, Any]]] | None:
    """The latest call whose arguments or result hold the text, with its result, and where it stands."""
    for k in range(len(shown) - 1, -1, -1):
        if old not in shown[k] or messages[k]["role"] == "user":
            continue
        for c in messages[k].get("tool_calls") or [{"id": messages[k].get("tool_call_id")}]:
            at = next((j for j in range(k, -1, -1) if any(x["id"] == c["id"] for x in messages[j].get("tool_calls") or [])), None)
            answer = next((m for m in messages[k:len(shown)] if m.get("tool_call_id") == c["id"]), None)
            if at is None or answer is None:
                continue
            [asked] = [x for x in messages[at]["tool_calls"] if x["id"] == c["id"]]
            pair = [messages[at] | {"tool_calls": [asked], "reasoning_content": ""}, answer]
            if any(old in _shown(m) for m in pair):
                return at, pair
    return None


def _tools(messages: list[dict[str, Any]], known: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Declare tools. The logs hold no schemas, so names and types come from the calls themselves.

    `known` holds the source's usual tools. Declaring only what an example calls would tell the model what to call.
    """
    seen: dict[str, dict[str, Any]] = defaultdict(dict, {n: dict(p) for n, p in (known or {}).items()})
    for m in messages:
        for c in m.get("tool_calls") or []:
            for key, value in c["function"]["arguments"].items():
                seen[c["function"]["name"]].setdefault(key, {"type": JSON_TYPES.get(type(value), "string")})
            seen[c["function"]["name"]]
    return [{"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": p}}}
            for n, p in sorted(seen.items())]


def _is_error(m: dict[str, Any]) -> bool:
    return m["role"] == "tool" and bool(FAILURE_RE.search(_tool_text(m["content"])))


def _slice(messages: list[dict[str, Any]], use: str, rules: dict[str, Any]) -> str:
    if use == "language_only":
        return "language"
    assistants = [m for m in messages if m["role"] == "assistant"]
    thinking = [m.get("reasoning_content") or "" for m in assistants]
    if not any(m.get("tool_calls") for m in assistants):
        return "reasoning" if any(thinking) else "trivial"
    errors = [i for i, m in enumerate(messages) if _is_error(m)]
    if errors and any(m["role"] == "assistant" for m in messages[errors[0]:]):
        return "recovery"
    return "planning" if max(map(len, thinking)) > rules["examples"]["planning_min_chars"] else "tool"


def _breaks_policy(messages: list[dict[str, Any]], source: str, rules: dict[str, Any]) -> bool:
    prompt = ""
    for m in messages:
        if m["role"] == "user":
            prompt = m["content"]
        elif m["role"] == "assistant":
            text = m["content"]
            if norm.should_drop_thai_prose(source, text, rules):
                return True
            if norm.has_cjk_leakage(f"{m.get('reasoning_content') or ''}\n{text}", prompt, rules):
                return True
    return False


def build_examples(record: dict[str, Any], rules: dict[str, Any], count: Count, catalog: Catalog | None = None) -> list[dict[str, Any]]:
    cfg, meta = rules["examples"], record["metadata"]
    source_msgs = _with_known_results(_one_turn_each(record["messages"]))
    known = (catalog or {}).get(meta["source"]) if meta.get("training_use", "full") == "full" else None
    session = hashlib.sha256(source_msgs[0]["content"].encode()).hexdigest()[:16]
    use = meta.get("training_use", "full")
    rename = _pseudonyms(session, rules)

    def hide(text: str) -> str:
        for pattern, mask in PERSONAL_RES:
            text = pattern.sub(mask, text)
        return rename(text)

    quoted = [json.loads(hide(json.dumps(t, ensure_ascii=False))) for t in dict.fromkeys(t for m in source_msgs for t in _edited(m))]
    shown = [_shown(m) for m in source_msgs] if quoted else []

    def clean(m: dict[str, Any]) -> dict[str, Any] | None:
        return _clean(m, meta["source"], rules, hide, quoted)

    full = [k for k, m in enumerate(source_msgs) if m["role"] == "user" and not NOTICE_RE.match(m["content"])
            and (k == 0 or len(_request(m["content"])) >= cfg["min_anchor_chars"])]
    examples, i, anchor = [], 0, None

    def trainable(m: dict[str, Any], effort: str) -> bool:
        """Not the reply a short request refers to, not a failed action, and not a turn whose thinking the log lost."""
        return (m["role"] == "assistant" and not m.get("context_only") and not m.get("failed")
                and bool(m["content"] or m.get("tool_calls")) and (effort == "off" or bool(m.get("reasoning_content"))))

    while i < len(source_msgs):
        first = source_msgs[i]
        if first["role"] != "user" or NOTICE_RE.match(first["content"]):
            i += 1
            continue
        lead: list[dict[str, Any]] | None = []
        if i == 0 or len(_request(first["content"])) >= cfg["min_anchor_chars"]:
            anchor = i
        else:
            lead = _lead(source_msgs, anchor, i)
        lead = None if lead is None else [clean(m) for m in lead]
        if lead is None or None in lead or (lead and count(lead) > cfg["max_tokens"] // 2):
            i += 1
            continue
        for m in lead:
            m["context_only"] = True
        window, size, end, seen, back = [], count(lead) if lead else 0, i, "", {}
        while end < len(source_msgs):
            m = clean(source_msgs[end])
            if m is None:
                break
            size += count([m])
            if size > cfg["max_tokens"]:
                break
            for old in _edited(source_msgs[end]):
                if old in seen or any(old in _shown(x) for _, pair in back.values() for x in pair):
                    continue
                at, pair = _call_that_showed(old, source_msgs[:i], shown[:i]) or (0, [])
                usable = [c for c in map(clean, pair) if c]
                if len(usable) == 2 and size + count(usable) <= cfg["max_tokens"] and any(k <= at for k in full):
                    back[pair[0]["tool_calls"][0]["id"]] = at, pair
                    size += count(usable)
            if quoted:
                seen += shown[end]
            window.append(m)
            end += 1
        if back:  # what was said before, in its order: the request of that time, the calls, and what the lead holds
            opener = max(k for k in full if k <= min(at for at, _ in back.values()))
            before = {opener: [source_msgs[opener]]}
            for at, pair in sorted(back.values(), key=lambda x: x[0]):
                before.setdefault(at, []).extend(pair)
            if lead:
                before.setdefault(anchor, [source_msgs[anchor]])
            if source_msgs[i - 1]["role"] == "assistant" and not source_msgs[i - 1].get("tool_calls"):
                before.setdefault(i - 1, [source_msgs[i - 1]])
            lead = [c for k in sorted(before) for c in map(clean, before[k]) if c]
            for m in lead:
                m["context_only"] = True
        window = lead + window
        start, led = i, len(lead)
        _mark_blind_edits(window)

        while window:
            effort = "high" if any(trainable(m, "high") for m in window) else "off"
            while len(window) > led and not trainable(window[-1], effort):  # an untrained tail is dead weight
                window.pop()
            if len(window) <= led or count(window, _tools(window, known), effort) <= cfg["max_tokens"]:
                break
            window.pop()
        found = len(window) - led
        i = start + found if found > 0 else max(end, start + 1)
        if found <= 0 or _breaks_policy(window, meta["source"], rules):
            continue
        for m in window:
            if m["role"] == "assistant":
                m["train"] = trainable(m, effort)
        window = _with_known_results(window)
        for m in window:
            m.pop("context_only", None)
            m.pop("failed", None)
        tools = _tools(window, known)
        kind, tokens = _slice(window, use, rules), count(window, tools, effort)
        if kind == "trivial" and tokens > cfg["trivial_max_tokens"]:
            continue
        examples.append({
            "messages": window, "tools": tools, "reasoning_effort": effort,
            "metadata": {"source": meta["source"], "model": meta["model"], "session": session,
                         "weight": meta["model_weight"], "slice": kind,
                         "tokens": tokens},
        })
    return examples


def assemble(pool: list[dict[str, Any]], rules: dict[str, Any]) -> tuple[list, list, dict[str, Any]]:
    """Weighted sampling without replacement up to each slice's token target, then a split by session.

    Examples with thinking are all kept, because they are the scarce kind. Examples without it then fill what is left of
    each target, up to `max_off_share` of all tokens, starting with the emptiest slice.
    """
    cfg = rules["examples"]
    rng = random.Random(cfg["seed"])
    shuffled = sorted(pool, key=lambda e: rng.random() ** (1 / max(e["metadata"]["weight"], 1e-6)), reverse=True)
    targets = {name: int(cfg["target_tokens"] * share) for name, share in cfg["slice_shares"].items()}
    taken: dict[str, list] = {name: [] for name in targets}

    room = {e["metadata"]["session"]: cfg.get("max_session_share", 1.0) * cfg["target_tokens"] for e in pool}

    def fits(e: dict[str, Any]) -> bool:
        """Keep one long session from setting the style of the whole dataset."""
        room[e["metadata"]["session"]] -= e["metadata"]["tokens"]
        return room[e["metadata"]["session"]] >= 0

    def tokens(examples: list) -> int:
        return sum(e["metadata"]["tokens"] for e in examples)

    for e in shuffled:
        if e["reasoning_effort"] != "off" and e["metadata"]["slice"] in taken and fits(e):
            taken[e["metadata"]["slice"]].append(e)

    def fill_off(name: str, budget: float) -> int:
        size, added = tokens(taken[name]), 0
        for e in shuffled:
            if e["metadata"]["slice"] != name or e["reasoning_effort"] != "off":
                continue
            if size + added >= targets[name] or added + e["metadata"]["tokens"] > budget:
                break
            if not fits(e):
                continue
            taken[name].append(e)
            added += e["metadata"]["tokens"]
        return added

    high = sum(map(tokens, taken.values()))
    share = cfg["max_off_share"]
    off_budget = high * share / (1 - share)
    off = 0
    for name in sorted(targets, key=lambda n: tokens(taken[n]) / max(targets[n], 1)):
        off += fill_off(name, off_budget - off)
    slices = {name: {"examples": len(ex), "tokens": tokens(ex), "target_tokens": targets[name],
                     "short_by": max(0, targets[name] - tokens(ex))} for name, ex in taken.items()}
    picked = [e for ex in taken.values() for e in ex]

    def held_out(e: dict[str, Any]) -> bool:
        digest = hashlib.sha256(f"{cfg['seed']}:{e['metadata']['session']}".encode()).hexdigest()
        return int(digest[:8], 16) / 2**32 < cfg["validation_share"]

    rng.shuffle(picked)
    train, val = [e for e in picked if not held_out(e)], [e for e in picked if held_out(e)]
    by_source = Counter()
    for e in picked:
        by_source[e["metadata"]["source"]] += e["metadata"]["tokens"]
    return train, val, {"slices": slices, "tokens_by_source": dict(by_source), "off_share": round(off / max(high + off, 1), 3),
                        "train": len(train), "validation": len(val)}


def qwen4_counter(folder: Path) -> Count:
    from transformers import PreTrainedTokenizerFast

    template = (folder / "chat_template.jinja").read_text(encoding="utf-8")
    tok = PreTrainedTokenizerFast(tokenizer_file=str(folder / "tokenizer.json"), chat_template=template)

    def count(messages: list[dict[str, Any]], tools: list | None = None, effort: str = "off") -> int:
        text = tok.apply_chat_template(messages, tools=tools or None, reasoning_effort=effort, tokenize=False)
        return len(tok.encode(text, add_special_tokens=False))

    return count


_worker: dict[str, Any] = {}


def _rules(config: Path) -> dict[str, Any]:
    """The rules plus the people's names to replace, which stay out of this public repository."""
    rules = load_rules(config)
    listed = config.resolve().parents[1] / rules["examples"]["private_names_file"]
    rules["examples"]["private_names"] = [n for n in listed.read_text(encoding="utf-8").splitlines() if n.strip()]
    return rules


def _catalog(paths: list[Path], keep: int) -> Catalog:
    """Each source's most used tools, with every parameter that the logs show for them."""
    uses: dict[str, Counter] = defaultdict(Counter)
    params: dict[tuple[str, str], Counter] = defaultdict(Counter)
    kinds: dict[tuple[str, str, str], dict[str, str]] = {}
    for path in paths:
        with path.open(encoding="utf-8") as f:
            for record in map(json.loads, f):
                source = record["metadata"]["source"]
                for m in record["messages"]:
                    for tool in _tools([_with_arguments(m)]) if m.get("tool_calls") else []:
                        name, props = tool["function"]["name"], tool["function"]["parameters"]["properties"]
                        uses[source][name] += 1
                        params[source, name].update(props.keys())
                        for key, kind in props.items():
                            kinds.setdefault((source, name, key), kind)
    return {source: {name: {key: kinds[source, name, key] for key, n in params[source, name].items() if n > 1}
                     for name, _ in names.most_common(keep)} for source, names in uses.items()}


def _start_worker(config: Path, tokenizer: Path, catalog: Catalog) -> None:
    _worker.update(rules=_rules(config), count=qwen4_counter(tokenizer), catalog=catalog)


def _build_line(line: str) -> list[dict[str, Any]]:
    return build_examples(json.loads(line), _worker["rules"], _worker["count"], _worker["catalog"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", type=Path, nargs="+")
    ap.add_argument("--tokenizer", type=Path, required=True, help="folder with tokenizer.json and chat_template.jinja")
    ap.add_argument("--config", type=Path, default=norm.DEFAULT_CONFIG_PATH)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    rules = load_rules(args.config)

    catalog = _catalog(args.inputs, rules["examples"]["declared_tools"])
    pool, seen = [], set()
    with ProcessPoolExecutor(args.workers, initializer=_start_worker, initargs=(args.config, args.tokenizer, catalog)) as workers:
        for path in args.inputs:
            with path.open(encoding="utf-8") as f:
                for examples in workers.map(_build_line, f, chunksize=8):
                    for e in examples:
                        key = hashlib.sha256(json.dumps(e["messages"], sort_keys=True).encode()).digest()
                        if key not in seen:
                            seen.add(key)
                            pool.append(e)
    train, val, manifest = assemble(pool, rules)
    available = defaultdict(lambda: {"examples": 0, "tokens": 0})
    for e in pool:
        available[e["metadata"]["slice"]]["examples"] += 1
        available[e["metadata"]["slice"]]["tokens"] += e["metadata"]["tokens"]
    turns = [m["train"] for e in train for m in e["messages"] if m["role"] == "assistant"]
    manifest.update(available=available, trained_turns=sum(turns), untrained_turns=len(turns) - sum(turns),
                    effort=dict(Counter(e["reasoning_effort"] for e in train)),
                    rules_sha256=hashlib.sha256(args.config.read_bytes()).hexdigest())
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("val", val)):
        with (args.out / f"{name}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in rows)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
