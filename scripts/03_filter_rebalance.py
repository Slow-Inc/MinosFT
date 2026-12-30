#!/usr/bin/env python3
"""Turn normalized sessions into Qwen4 training examples (#13).

An example is a run of messages from a self-contained starting point: the start of a session, or a later user turn long
enough to stand alone. A task that is longer than one example goes on in further ones, each of which first shows the
request and every call so far (`history`), so that the model does not learn to act on things it cannot see.

Each output line: {"messages", "tools", "reasoning_effort", "metadata"}. An assistant message carries `train`: false when
the log did not record its thinking, so that a gap in the log is not taught as a decision not to think.
A tool message that showed a picture carries `images`: [{"path", "width", "height"}], the files that
`02 --images-dir` wrote; `content` stays text, and the trainer puts each picture after it (#99).

    python scripts/03_filter_rebalance.py --tokenizer DIR data/interim/full_normalized.jsonl ...

A tool-use example (slices tool, recovery, planning) is selected only when it has thinking, teaches at least
`min_taught_chars_per_token`, and is among the `max_examples_per_session` of its session that teach most for their size (#80);
a session's opening example that passes the first two is always among them (#99).
Thai thinking of Opus 5.5 / Sonnet must already be translated: run `05_translate_claude_thinking.py apply` first (#78).
Thinking is taught only from the models in `thinking_models` (#86). Any other model is language data: its prose answers
without tools are taught without thinking, and its tool-use examples are left out.

`--examples FILE` (repeatable) adds examples built elsewhere, such as a thinking backfill. One whose prompt and tool
results match a pool example replaces it, so the pool holds one version of each; the counts go to the manifest.
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import importlib.util
import itertools
import json
import math
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.v5_distill.extractor import (
    compute_session_id as _session_id_from_messages,
    is_benchmark_messages as _is_benchmark_messages,
)
from scripts.v5_distill.adaptive_tier import detect_benchmark_pack, infer_effort
from scripts.v5_distill.gates import BROKEN_URL_FRAGMENT_RE, REPO_PATH_ROOTS
from scripts.v5_distill.rubric_v1_12 import (
    RUBRIC_VERSION,
    load_rubric_document,
    normalize_behavior_tags,
    validate_primary_behavior,
)

_spec = importlib.util.spec_from_file_location("redact_normalize", ROOT / "scripts" / "02_redact_normalize.py")
norm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(norm)
_spec = importlib.util.spec_from_file_location("chat_mask", ROOT / "train" / "chat_mask.py")
chat_mask = importlib.util.module_from_spec(_spec)  # what the trainer counts for a picture is what an example may hold
_spec.loader.exec_module(chat_mask)
load_rules = norm.load_rules

CONTROL_RE = re.compile(r"<\|([a-z_]+)\|>")  # it would be tokenized as a real turn boundary
# A failure the tool reports, not the word "error" in a file it printed
FAILURE_RE = re.compile(
    r"^\s*(?:<tool_use_error>|(?:\w+)?(?:Error|Exception)\b\s*:|error(?:\[\w+\])?:|fatal:|Traceback \(most recent call last\)"
    r"|Script failed\b|(?:Process |Command |The command failed with )?(?:exit(?:ed with)? code):? *[1-9]|FAILED\b)|command not found|is not recognized as"
    r"|PreToolUse:\S+\s+hook error|too complex to verify that it stays inside the worktree"
    # #38: a harness refusal, a harness fault, a patch that did not apply, and a PowerShell error record, which exits 0.
    # NativeCommandError is left out: PowerShell gives it to anything a program writes to stderr, also to progress lines
    r"|^[^\n]{0,60}Permission for this (?:action|command) was denied|^\s*(?:INVALID_ARGS\b|Internal Error\b|apply_patch verification failed)"
    r"|^\s*\+ FullyQualifiedErrorId\s*:\s*(?!\s|NativeCommandError)",
    re.MULTILINE | re.IGNORECASE)
REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)  # Antigravity's wrapper
NOTICE_RE = re.compile(
    r"\s*(?:Your claude\.ai usage limit has reset\.|Something went wrong while you were working\.|A session-scoped Stop hook is now active with condition:|Output token limit hit\. Resume directly|\[(?:SYSTEM NOTIFICATION|handback-send-enforce|Your previous response had|Usage limit reached;|Earlier usage-limit notes)|# AGENTS\.md instructions|Base directory for this skill:"
    r"|<(?:skill>|task-notification|system-reminder|local-command|command-|bash-|environment_context|recommended_plugins"
    r"|subagent_notification|hook_prompt|in-app-browser-context|turn_aborted)|Goal check-in:|This session is being continued|Another Claude session sent a message|Stop hook feedback|\[Request interrupted"
    r"|The coordinator sent a message while you were working:|Comments on artifact URI:|Continue if you have next steps, or stop and ask for clarification|\(Re-invocation of /|/(?:compact|clear|reset|new)\b\s*$)")
# Harness control messages that must not enter history/anchors: usage-limit and
# auto-continue notices, and local /compact command wrappers (#141 raw-data
# cleansing). Other NOTICE_RE entries (e.g. continuation summaries and
# system-reminders) stay in history by design.
HARNESS_CONTROL_NOTICE_RE = re.compile(
    r"^\s*(?:"
    r"Your claude\.ai usage limit has reset\..*"
    r"|\[Earlier usage-limit notes no longer apply\b.*"
    r"|Something went wrong while you were working\..*"
    r"|A session-scoped Stop hook is now active with condition:.*"
    r"|Output token limit hit\. Resume directly.*"
    r"|<local-command-caveat>.*?</local-command-caveat>"
    r"|<command-name>.*?</command-name>.*"
    r"|<local-command-stdout>.*?</local-command-stdout>"
    r")\s*$",
    re.DOTALL,
)
# These run on JSON text, so a mail may stand right after an escape such as \n
PERSONAL_RES = ((re.compile(r"(?:(?<=\\n)|(?<=\\r)|(?<=\\t)|(?<![\\\w.+-]))(?!(?:git|no-?reply)@)[\w.+-]+@(?!example\.)(?:[\w-]+\.)+"
                            r"(?:com|org|net|edu|gov|io|dev|app|ai|co|me|info|th|jp|uk|de)(?![\w-])"), "<EMAIL>"),
                (re.compile(r"(?<![\w.-])0[689]\d-?\d{3}-?\d{4}(?![\w-]|\.\d)"), "080-000-0000"),
                (re.compile(r"(?<![A-Za-z0-9])(?:(?-i:DESKTOP-[A-Z0-9]{7})|DESKTOP-(?=[A-Z]*[0-9])[A-Z0-9]{7})(?![A-Za-z0-9])",
                            re.IGNORECASE), "<HOST>"))  # in lower case only with a digit: `desktop-contact` is a file name (#72)
HEADLINES_RE = re.compile(r"(?:\s*\*\*[^*\n]+\*\*\s*)+")  # Codex logs only the titles of its thinking
# A progress line that Claude Code's thinking summaries put between the thoughts of a long write: one sentence,
# "Still <verb>ing ..." or "Writing ...", that ends in an ellipsis. All 849 such lines of the pool had this form (#93).
# The blank lines after it go with it
PROGRESS_LINE_RE = re.compile(r"^(?:Still \w+ing|Writing)\b(?:(?![.!?][ \t])[^\n])*(?:\.\.\.|\u2026)[ \t]*(?:\n+|\Z)", re.MULTILINE)
STAMP_RE = re.compile(r"(?:(?:Created|Completed) At: \S+\s*\n)+")  # Antigravity puts it above every tool result
BLOCK_JOIN_RE = re.compile(r"""['"]\}, \{'type': 'input_text', 'text': ['"]""")
# The redactor's path masks are not something a model should learn to type, so they become ordinary paths
ROOTS = REPO_PATH_ROOTS
UNIQUE_NAME_CHARS = 10  # a private name of this length cannot be part of an ordinary word
PEOPLE = ("acme-labs", "northwind-dev", "kestrel-io", "bluefin-apps", "harborline", "tessera-hq")
JSON_TYPES = {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", dict: "object"}
Count = Callable[..., int]
Catalog = dict[str, dict[str, dict[str, Any]]]  # source -> tool -> parameter schemas
TEMPLATE_TAG_RE = re.compile(r"<(/?)(think|tool_call|tool_response)>")  # single special tokens in the Qwen4 tokenizer
LINE_NUMBER_RE = re.compile(r"^[ \t]*\d+(?::[ ]?|\t|→)", re.MULTILINE)  # what a read tool puts before each line
WAITING_RE = re.compile(r"\b(?:wait(?:ing)?|still (?:running|going|paused|building)|standing by)\b|กำลังรอ|รอผล", re.IGNORECASE)
WAITING_MAX_CHARS = 300  # a longer text counts as waiting only when it ends that way
WAITING_LAST_CHARS = 120
MASK_RE = re.compile(r"\[REDACTED|<(?:EMAIL|HOST|REPO|WORKSPACE|USER)>")
PICTURE_RE = re.compile(r"\.(?:png|jpe?g|webp|gif)$", re.IGNORECASE)
PICTURE_RESULT_RE = re.compile(r"data:image/|'type': 'input_image'|captured screenshot", re.IGNORECASE)
USER_IMAGE_RE = re.compile(r"\[Image:", re.IGNORECASE)
# What Claude Code says in the user role when it hands a picture to the model. A notice of the harness, not a request (#95)
IMAGE_NOTICE_RE = re.compile(r"(?:\s*\[Image: original [^\]\n]*\])+\s*")
FERNET_RE = re.compile(r"gAAAAAB[A-Za-z0-9_-]{40,}")
TEACHER_SIG_RE = re.compile(
    r"(?im)"
    r"Co-Authored-By:[^\n'\",`]{0,80}(?:Claude|Anthropic|Gemini|OpenAI|Codex)[^\n'\",`]*"
    r"|Claude-Session:\s*\S+"
    r"|^[ \t]*[^\n'\"]{0,40}Generated with \[?Claude Code[^\n'\"]*"
    r"|(?:\*)?Posted by [^\n'\",`*]{0,80}(?:Claude|Gemini|Opus|Sonnet|GPT|Codex)[^\n'\",`*]*(?:\*)?"
)
WRITE_TOOLS = ("Write", "write", "write_file", "apply_patch")  # these may name a file that does not exist yet
CHANGE_TOOLS = (*WRITE_TOOLS, "Edit", "edit", "edit_file")
VERIFY_RE = re.compile(r"pytest|unittest|\b(?:npm|bun|pnpm|yarn) (?:run )?(?:test|build)|ctest|cargo (?:test|build)|\btsc\b|\bruff\b|vitest|go test"
                       r"|\bmake\b|playwright|\bcmake\b|\bninja\b|\bnvcc\b|\bg\+\+\b|\bclang\+\+\b|\bbiome\b|\beslint\b|\bprettier\b|\bmypy\b|\bpyright\b|\bjest\b|\bmocha\b"
                       r"|node\s+--(?:test|check)|bash\s+-n|\bshellcheck\b|msbuild|dotnet\s+(?:build|test)|\bgradle\b|\bmvn\b|build-[^\s]*\.bat", re.IGNORECASE)
READ_TOOLS = ("Read", "read", "read_file", "view_file")
# What a test, build or lint run prints when it found a problem in the code, as opposed to failing to run at all
CHECK_FAILURE_RE = re.compile(r"^(?:FAILED|ERROR) \S+::|\b[1-9]\d* failed\b|\bAssertionError\b|ERROR collecting|^FAILED \((?:failures|errors)="
                              r"|^ERROR: test|^FAIL\b|^--- FAIL|^\(fail\)|\b\d+ problems? \([1-9]\d* errors?|\b[1-9]\d* tests failed out of"
                              r"|\berror TS\d+|\berror\[E\d+\]|error: could not compile|\berror CS\d+|Build FAILED"
                              r"|\bFound [1-9]\d* errors?\b|^\S+:\d+:\d+: (?:fatal )?error:", re.MULTILINE)
# What shows the check itself never ran properly; it outweighs anything above that the same output happens to contain
CHECK_BROKEN_RE = re.compile(r"command not found|is not recognized as|No module named \w|INTERNALERROR|\bE902\b")
CODEX_CALL_RE = re.compile(r"\btools\.(\w+)\(")
CODEX_COMMANDS = ("exec_command", "shell_command", "apply_patch")
CODEX_ONLY_TOOLS = ("js", "wait", "request_user_input_async")  # they drive Codex's own browser and script cells
CLAUDE_ONLY_TOOLS = ("ToolSearch", "Monitor", "TaskStop", "PushNotification", "SendMessage", "ReadNotifications")
SHELL_TOOLS = ("Bash", "bash", "exec_command", "shell_command", "run_command")
POLL_CMD_RE = re.compile(
    r"\b(?:until|while)\s+[^\n]{0,200}do\s+sleep\s+\d+"
    r"|\bfor\b[^\n]{0,120}\bdo\b[^\n]{0,120}\bsleep\s+\d+"
    r"|^\s*sleep\s+\d+\s*(?:;|&&)|^\s*echo ok\s*$",
    re.IGNORECASE,
)
CLAUDE_INTERNAL_PATH_RE = re.compile(r"\.claude[\\/]projects[\\/][^\\/\n\"']{1,160}", re.IGNORECASE)
_SEP = r"(?:\\\\|/|\\)+"
# The folder that Claude Code gives a session for its scratch files and task output: under the user's Temp folder or
# a variable that names it, `claude/s/<number>/scratchpad` or, in an older version, `claude/<slug>/<session>[/tasks|/scratchpad]`
CLAUDE_TEMP_PATH_RE = re.compile(
    rf"(?:(?:(?:[A-Za-z]:|/[a-z])?{_SEP}Users{_SEP}[^\\/\n\"']+{_SEP}|~{_SEP})?AppData{_SEP}Local{_SEP}Temp|\$(?:env:)?TE?MP\b|%TE?MP%)"
    rf"{_SEP}claude{_SEP}(?:s{_SEP}\d+{_SEP}scratchpad|(?:[0-9a-f]+|<[A-Z_]+>){_SEP}[0-9a-f-]+(?:{_SEP}(?:tasks|scratchpad))?)",
    re.IGNORECASE,
)
BENCH_FOLDER_RE = re.compile(
    r"(?:(?:Opus(?:\s|%20)+5\.6|Fable(?:\s|%20)+5\.2)(?:\\\\|/|\\)+(?:(?:Underspecified|Awwwards|Frontend|Reasoning)-Benchmark|Benchmark|SWE-Bench-Real)|(?:Underspecified|Awwwards|Frontend|Reasoning|Claude-Creativity)-Benchmark|SWE-Bench-Real)",
    re.IGNORECASE,
)
VISUAL_CLAIM_RE = re.compile(r"จากรูป|ในภาพ|Visual inspection reveals|Formulate options indicate")
# A brief from an orchestrating agent is subagent work and stays (#25). Left out: the PAL planning role, whose answers
# are PAL's own JSON schema, and probes or benchmarks that are not tasks.
SKIP_PROMPT_RE = re.compile(
    r"You are the planning agent operating|bench_edit\.py|Reply with exactly:\s*STDIN_OK"
)
TANK_PROMPT_RE = re.compile(r"A tank holds \d+ litres\.")
DOUBLE_DRIVE_URI_RE = re.compile(r"file:///([A-Za-z]):\1:/")
READ_ONLY_TOOLS = (*READ_TOOLS, "Grep", "grep", "Glob", "glob", "manage_task")
READ_ONLY_CMD_RE = re.compile(
    r"^\s*(?:git\s+(?:log|status|diff)\b|Select-String\b|Get-\w+|ls\b|cat\b|head\b|tail\b|grep\b|rg\b|nvidia-smi\b|find\b|Test-Path\b|pwd\b)",
    re.IGNORECASE,
)
WRITE_CMD_RE = re.compile(
    r">|\b(?:git\s+(?:commit|push|add|checkout|reset|merge|rebase)|rm|mv|cp|mkdir|pip\s+install|npm\s+install|sed\s+-i|Set-Content|Add-Content|Out-File|New-Item|Remove-Item)\b",
    re.IGNORECASE,
)
BLOAT_THINK_CHARS = 1500
LOOP_THINK_CHARS = 2500
LOOP_PARA_MIN_WORDS = 25
LOOP_PARA_JACCARD = 0.45
WORD_RE = re.compile(r"\w+")
OPENAI_CITE_RE = re.compile(r"\ue200[^\ue201]{0,200}\ue201")
SWARM_UI_LINK_RE = re.compile(r"\[Open the Swarm UI\]\(sidecar://swarm/[^)\n]*\)")
THAI_WAITING_PREFIX_RE = re.compile(r"^\s*กำลัง[^\n]{5,120}(?:รอสักครู่|รอผลสักครู่|สักครู่ครับ)\s*")
CODEX_HEADER_RE = re.compile(r"\AScript completed\nWall time [\d.]+ seconds?\nOutput:\n+")
BARE_KEY_RE = re.compile(r'("(?:\\.|[^"\\])*")|([{,]\s*)([A-Za-z_]\w*)\s*:', re.DOTALL)
FLATTERY_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2705\u2728]|100%|ถูกต้อง(?:ที่สุด|เลย|แล้ว)?(?:ครับ|ค่ะ)|เฉียบ|ยอดเยี่ยม|สุดยอด|เข้าใจถูก|พูดถูก"
                         r"|game.?changer|great question", re.IGNORECASE)
CLEARED = "[Old tool result content cleared]"  # what Claude Code puts in place of old results in a long task
PICTURE_CLEARED = "[Earlier image cleared]"  # in place of a picture older than the `keep_images` latest of an example
OMITTED = "[Earlier steps of this task were removed to save space.]"
MIN_LATEST_STEPS = 5  # fewer than these do not show what the work is about
FILE_NAME_RE = re.compile(r"[\w-]+\.(?:py|pyi|ipynb|tsx?|jsx?|mjs|cjs|json|jsonl|md|ya?ml|toml|cpp|cc|c|h|hpp|cu|css|html|sh|ps1|bat|sql|txt|log)\b", re.IGNORECASE)
CUT = "\n...[TRUNCATED]...\n"
MIN_REQUEST_CHARS = 400  # a request is not cut below this
OLD_TEXT_KEYS = ("old_string", "old_str", "Target", "TargetContent")
# What a turn can only have read: a dotted or slashed name, an identifier of ten or more characters (with an underscore,
# a digit or a capital inside it: an ordinary word is none), a number of four or more digits. A turn that writes one
# after a result cut down to its ends used text the example may not show (#96)
READ_WORD_RE = re.compile(r"[\w$-]+(?:[./\\][\w$-]+)+|(?=\w*(?:[_\d]|[a-z][A-Z]))[A-Za-z_]\w{9,}|\d{4,}")


def _pseudonyms(session: str, rules: dict[str, Any]) -> Callable[[str], str]:
    """Replace path masks and people's names, the same way throughout one session.

    A short name counts after an escape as well: `\\nname` in quoted output, `\\bname` in a pattern (#81).
    """
    rng = random.Random(session)
    user, people = rng.choice(("dev", "sam", "alex", "kim")), rng.sample(PEOPLE, len(PEOPLE))
    names = sorted(rules["examples"].get("private_names", ()), key=len, reverse=True)
    lookup = {n.lower(): people[k % len(people)] for k, n in enumerate(names)}
    lookup |= {"<repo>": rng.choice(ROOTS), "<workspace>": f"C:/Users/{user}", "<user>": user}
    pattern = re.compile("|".join(["<REPO>", "<WORKSPACE>", "<USER>"]
                                  + [re.escape(n) if len(n) >= UNIQUE_NAME_CHARS else
                                     rf"(?:(?<![A-Za-z0-9])|(?<=\\[bnrt])){re.escape(n)}(?![A-Za-z0-9])" for n in names]), re.IGNORECASE)
    def rename(text: str) -> str:
        # Repair legacy pre-fix URL corruption before replacing <REPO>: the old
        # GITHUB_REPO_PATH_RE matched the `s:` inside `https://github...` and
        # produced `http<REPO>.com`; left un-repaired it became httpC:/work.com.
        repaired = BROKEN_URL_FRAGMENT_RE.sub("https://github", text)
        return pattern.sub(lambda m: lookup[m[0].lower()], repaired)

    return rename


def _tool_text(text: str) -> str:
    """A tool's output without the packaging its harness adds."""
    if text.startswith("[{'type': 'input_text'"):
        try:
            text = "".join(block.get("text", "") for block in ast.literal_eval(text))
        except (ValueError, SyntaxError):  # cut in the middle by the normalizer
            text = BLOCK_JOIN_RE.sub("", text)[len("[{'type': 'input_text', 'text': '"):]
            text = text.replace("\\r", "").replace("\\n", "\n").replace("\\t", "\t").replace("\\'", "'")
    text = CODEX_HEADER_RE.sub("", text.replace("\r\n", "\n"))
    text = STAMP_RE.sub("", text, count=1).lstrip("\n")
    if text.startswith('{"chunk_id"') and '"output":' in text:
        head, _, body = text.partition('"output":')
        code = re.search(r'"exit_code":\s*([1-9]\d*)', head)
        try:
            body = json.JSONDecoder().raw_decode(body.lstrip())[0]
        except json.JSONDecodeError:  # cut in the middle by the normalizer
            body = body.lstrip()[1:].replace("\\r", "").replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"')
        text = (f"exit code: {code[1]}\n" if code else "") + body
        text = text.replace("\r\n", "\n")
    stripped = text.strip("\n")
    return "(no output)" if not stripped or stripped == "{}" else stripped


# Known boolean tool parameters that some logs serialize as "true"/"false" strings (#110).
BOOL_TOOL_ARGS = frozenset({"run_in_background", "replace_all", "dangerouslyDisableSandbox", "allow_large"})
_BOOL_STRINGS = {"true": True, "false": False}
# Shell commands that write or patch source files via heredoc/inline python/redirect instead of Edit/Write (#110).
BASH_FILE_HACK_RE = re.compile(
    r"(?:\bcat\s+[^\n]*<<|\b(?:python3?|node)\b[^\n]*<<[^\n]*\n[\s\S]{0,4000}\b(?:open\(|writeFile|write_text)\b"
    r"|\bpython3?\s+-c\b[^\n]*\b(?:open\(|write_text)\b"
    r"|\bsed\s+-i\b|\b(?:Set-Content|Out-File)\b"
    r"|>\s*['\"]?[^\s'\"]+\.(?:py|ts|tsx|js|jsx|mjs|cjs|html|css|scss|json|yaml|yml|toml|rs|go|java|cpp|c|h)\b)",
    re.IGNORECASE,
)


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
            else:
                coerced = {
                    k: (_BOOL_STRINGS[v.strip().lower()] if k in BOOL_TOOL_ARGS and isinstance(v, str) and v.strip().lower() in _BOOL_STRINGS else v)
                    for k, v in args.items()
                }
                args = coerced
            calls.append({**c, "function": {"name": c["function"]["name"], "arguments": args}})
        m = m | {"tool_calls": calls}
    return m


def _strip_sigs(value: Any) -> Any:
    """Remove teacher-model attribution trailers so the fine-tuned model does not mimic them."""
    if isinstance(value, dict):
        return {k: _strip_sigs(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_sigs(v) for v in value]
    if isinstance(value, str):
        cleaned = TEACHER_SIG_RE.sub("", value)
        return re.sub(r"\n{3,}", "\n\n", cleaned).strip("\n") if cleaned != value else value
    return value


def _clean(m: dict[str, Any], source: str, rules: dict[str, Any], hide: Callable[[str], str], quoted: list[str],
           model: str | None = None, used: Iterable[str] = ()) -> dict[str, Any]:
    """One message in the form the Qwen4 template takes. `quoted`: text that edits replace. `model`: of the turns that name none.

    `used`: the words of READ_WORD_RE in the turn that answers this tool result. Those that the cut result no longer
    shows are left on the message as `cut_words`, for _mark_unread_words().
    """
    text = json.dumps(m, ensure_ascii=False)
    non_tool_text = json.dumps({k: v for k, v in m.items() if k != "tool_calls"}, ensure_ascii=False)
    special_in_text = bool(CONTROL_RE.search(non_tool_text) or TEMPLATE_TAG_RE.search(non_tool_text))
    text, tokens = CONTROL_RE.subn(r"<|\1 |>", text) if "<|" in text else (text, 0)
    text, tags = TEMPLATE_TAG_RE.subn(r"<\1\2 >", text) if "<" in text else (text, 0)
    text = hide(text)
    low = text.lower()
    if "claude" in low and ("temp" in low or "tmp" in low):
        text = CLAUDE_TEMP_PATH_RE.sub("./tmp_work", text)
    if "benchmark" in low or "swe-bench-real" in low:
        text = BENCH_FOLDER_RE.sub("workspace", text)
    if "file:///" in text:
        text = DOUBLE_DRIVE_URI_RE.sub(r"file:///\1:/", text)
    if "\ue200" in text:
        text = OPENAI_CITE_RE.sub("", text)
    if "sidecar://swarm/" in text:
        text = SWARM_UI_LINK_RE.sub("", text)
    m = json.loads(text)
    if tokens + tags and m["role"] == "assistant" and special_in_text:
        m.setdefault("failed", "template_tag")  # a tag in prose/thinking is no longer what the teacher wrote
    if m["role"] == "user":
        m["content"] = _request(m["content"])
    if m["role"] == "assistant" and isinstance(m.get("content"), str) and m["content"].lstrip().startswith("กำลัง"):
        trimmed = THAI_WAITING_PREFIX_RE.sub("", m["content"], count=1)
        if trimmed.strip():
            m["content"] = trimmed
    thinking = m.get("reasoning_content") or ""
    if m["role"] == "assistant" and PROGRESS_LINE_RE.search(thinking):
        thinking = m["reasoning_content"] = PROGRESS_LINE_RE.sub("", thinking).rstrip()
    writer = m.get("model", model)
    if m["role"] == "assistant" and (not _teaches_thinking(writer, rules["examples"]) or HEADLINES_RE.fullmatch(thinking)
                                     or norm.should_drop_thai_prose(source, thinking, rules, model=writer)):
        m["reasoning_content"] = ""
    if m["role"] == "tool":
        m["content"] = "" if m.get("images") and not m["content"].strip() else _tool_text(m["content"])  # the picture is the output
        limit = rules["examples"]["max_tool_result_chars"]
        cut = {"truncation": {**rules["truncation"], "max_tool_result_chars": limit,
                              "head_chars": limit // 2, "tail_chars": limit // 4}}
        whole = m["content"]
        m["content"] = _cut_around(whole, quoted, limit, used) or norm.truncate_tool_result(whole, cut)[0]
        gone = sorted({w for w in used if w in whole and w not in m["content"]}) if len(whole) > limit else []
        if gone:
            m["cut_words"] = gone
    return _strip_sigs(_with_arguments(m))


def _cut_around(text: str, quoted: Iterable[str], limit: int, used: Iterable[str] = (), room: int | None = None) -> str | None:
    """A long result cut down to its ends and the lines that a later edit quotes or that the next turn uses (#96).

    None when it is short or holds none of them. Without a quoted line the ends are those of truncate_tool_result, and
    the lines with an error that it keeps from the middle are kept here as well. `room`: characters for the quoted
    lines, when that is not `limit`.
    """
    if len(text) <= limit:
        return None
    plain, lines, spans, room = _plain(text), text.split("\n"), [], limit if room is None else room
    for old in quoted:
        at = plain.find(old)
        if at >= 0:
            first = plain.count("\n", 0, at)
            span = (max(0, first - 3), first + old.count("\n") + 4)
            size = len("\n".join(lines[slice(*span)]))
            if span not in spans and size <= room:
                spans.append(span)
                room -= size
    by_edit = bool(spans)
    head, tail = (limit // 4, limit // 8) if by_edit else (limit // 2, limit // 4)
    words = [w for w in dict.fromkeys(used) if w in text and w not in text[:head] and w not in text[-tail:]]

    def keep(wanted: Callable[[str], Any]) -> None:
        nonlocal room
        at = 0
        for n, line in enumerate(lines):
            inside = at >= head and at + len(line) <= len(text) - tail and not any(a <= n < b for a, b in spans)
            at += len(line) + 1
            if inside and len(line) <= room and wanted(line):
                spans.append((n, n + 1))
                room -= len(line)

    if words:
        keep(lambda line: any(w in line for w in words))
        if not by_edit:  # this result does not go to truncate_tool_result, which keeps the error lines of the middle
            keep(norm.ERROR_LINE_RE.search)
    if not spans:
        return None
    joined: list[list[int]] = []
    for a, b in sorted(spans):  # lines that follow each other are one piece
        if joined and a <= joined[-1][1]:
            joined[-1][1] = max(b, joined[-1][1])
        else:
            joined.append([a, b])
    return CUT.join([text[:head], *("\n".join(lines[a:b]) for a, b in joined), text[-tail:]])


def _picture_sizes(messages: Iterable[dict[str, Any]]) -> list[int]:
    """What each picture of these messages costs: the pads that the model's processor makes of it, and two tokens around them."""
    return [chat_mask.picture_pads(p["width"], p["height"]) + 2 for m in messages for p in m.get("images") or ()]


def _picture_tokens(messages: Iterable[dict[str, Any]], keep: int | None = None) -> int:
    """What the pictures of these messages cost; with `keep`, what the latest `keep` of them do."""
    sizes = _picture_sizes(messages)
    return sum(sizes if keep is None else sizes[max(len(sizes) - keep, 0):])


def _with_pictures(messages: list[dict[str, Any]], keep: int) -> list[dict[str, Any]]:
    """The session with its pictures where an example can show them (#99); with `keep` 0, as text only.

    The notice that Claude Code adds after a picture goes when the picture itself is there, and stays in its place when not.
    """
    kept, shown = [], False
    for m in messages:
        if not keep:
            m = {k: v for k, v in m.items() if k != "images"}
        elif shown and m["role"] == "user" and IMAGE_NOTICE_RE.fullmatch(m["content"]):
            continue
        if m.get("images"):
            shown = True
        elif m["role"] != "tool":  # a result without a picture may stand between a picture and its notice
            shown = False
        kept.append(m)
    return kept


def _keep_latest_pictures(window: list[dict[str, Any]], keep: int) -> None:
    """Only the `keep` latest pictures of an example stay; a message with an older one says that it was cleared."""
    for m in reversed(window):
        held = len(m.get("images") or ())
        if held > keep:
            m["images"] = m["images"][held - keep:]
            if not m["images"]:
                del m["images"]
            m["content"] = PICTURE_CLEARED if m["content"] in ("", "(no output)") else f"{m['content']}\n{PICTURE_CLEARED}"
        keep = max(keep - held, 0)


def _is_notice(text: str) -> bool:
    """A user-role message that the harness wrote: no example starts at it, and it is not what a task asks."""
    return bool(NOTICE_RE.match(text) or IMAGE_NOTICE_RE.fullmatch(text))


def _strip_harness_control_notices(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop harness control messages from history, not only from anchor selection."""
    return [
        m for m in messages
        if not (m.get("role") == "user" and HARNESS_CONTROL_NOTICE_RE.match(str(m.get("content") or "")))
    ]


def _request(text: str) -> str:
    match = REQUEST_RE.search(text)
    return match[1] if match and match[1] else text  # an approval button sends an empty request


def _command_in_script(script: str) -> dict[str, Any] | None:
    """The one command that a Codex script runs, as a plain call; None when the script is a program of its own."""
    found = CODEX_CALL_RE.findall(script)
    if len(found) != 1 or found[0] not in CODEX_COMMANDS:
        return None
    text = script[script.index(f"tools.{found[0]}(") + len(f"tools.{found[0]}("):]
    try:
        value, _ = json.JSONDecoder().raw_decode(BARE_KEY_RE.sub(lambda m: m[1] or f'{m[2]}"{m[3]}":', text))
    except json.JSONDecodeError:
        return None
    return {"name": found[0], "arguments": value if isinstance(value, dict) else {"input": value}}


def _portable(messages: list[dict[str, Any]], source: str, rules: dict[str, Any]) -> list[dict[str, Any]]:
    """The session without what only its own harness has: bookkeeping tools, and Codex's scripts around single commands."""
    skip, dropped, kept = tuple(rules["examples"]["bookkeeping_tools"]), set(), []
    for m in messages:
        if m["role"] == "tool" and m["tool_call_id"] in dropped:
            continue
        if m.get("tool_calls"):
            dropped |= {c["id"] for c in m["tool_calls"]
                        if any(fnmatch.fnmatch(c["function"]["name"], pat) for pat in skip)}
            calls, harness_calls, program = [], [], False
            for c in _with_arguments(m)["tool_calls"]:
                if c["id"] in dropped:
                    continue
                name = c["function"]["name"]
                if source == "codex" and name == "exec":
                    plain = _command_in_script(str(c["function"]["arguments"].get("input", "")))
                    program |= plain is None
                    c = c | {"function": plain or c["function"]}
                    name = c["function"]["name"]
                is_harness = (
                    (source == "claude" and (name in CLAUDE_ONLY_TOOLS or name.startswith("mcp__")))
                    or (source == "codex" and name in CODEX_ONLY_TOOLS)
                )
                if is_harness:
                    harness_calls.append(c)
                    continue
                calls.append(c)
            if harness_calls:
                if calls:
                    dropped |= {c["id"] for c in harness_calls}  # mixed turn: strip harness calls only
                else:
                    calls = harness_calls
                    program = True  # pure harness turn stays context-only and failed
            if not calls and not m["content"]:
                continue
            m = {k: v for k, v in m.items() if k != "tool_calls"} | ({"tool_calls": calls} if calls else {}) | ({"failed": "harness_tool"} if program else {})
        kept.append(m)
    return kept


def _is_waiting(text: str) -> bool:
    text = text.strip()
    return bool(WAITING_RE.search(text if len(text) <= WAITING_MAX_CHARS else text[-WAITING_LAST_CHARS:]))


def _is_readonly_call(call: dict[str, Any]) -> bool:
    name = call["function"]["name"]
    if name in READ_ONLY_TOOLS:
        return True
    if name in SHELL_TOOLS or name == "PowerShell":
        args = call["function"]["arguments"]
        cmd = next((str(args[k]) for k in ("command", "cmd", "CommandLine") if isinstance(args, dict) and args.get(k)), "")
        return bool(cmd and READ_ONLY_CMD_RE.match(cmd) and not WRITE_CMD_RE.search(cmd))
    return False


def _is_shell_write(call: dict[str, Any]) -> bool:
    name = call["function"]["name"]
    if name not in SHELL_TOOLS and name != "PowerShell":
        return False
    args = call["function"]["arguments"]
    cmd = next((str(args[k]) for k in ("command", "cmd", "CommandLine") if isinstance(args, dict) and args.get(k)), "")
    return bool(cmd and (WRITE_CMD_RE.search(cmd) or "<<" in cmd))


EPHEMERAL_PATH_RE = re.compile(
    r"(?:^|[\\/])(?:tmp|temp|scratch|scratchpad|agent-work|tmp_work)(?:[\\/]|$)|\.output(?:$|[\"'\s])",
    re.IGNORECASE,
)


def _is_ephemeral_path(path: str) -> bool:
    """A scratch/task-output path is not a guessed repository path."""
    return bool(CLAUDE_TEMP_PATH_RE.search(path) or EPHEMERAL_PATH_RE.search(path))


def _has_restated_paragraph(thinking: str) -> bool:
    if len(thinking) <= LOOP_THINK_CHARS:
        return False
    paras = [set(WORD_RE.findall(p.lower())) for p in thinking.split("\n\n")]
    paras = [p for p in paras if len(p) >= LOOP_PARA_MIN_WORDS]
    n = len(paras)
    # Long progressive thinking summaries (e.g. Fable 5.2 / Opus 5.6 showThinkingSummaries with 100-220 paragraphs)
    # naturally share technical nouns across distant sections; scan local windows (i+1..i+3) with proportional threshold.
    long_summary = n > 30
    threshold_pairs = max(3, n // 10) if long_summary else 1
    hits = 0
    for i in range(n):
        j_end = min(i + 4, n) if long_summary else n
        for j in range(i + 1, j_end):
            union = paras[i] | paras[j]
            if not union:
                continue
            jac = len(paras[i] & paras[j]) / len(union)
            if jac >= 0.85:
                return True
            if jac >= LOOP_PARA_JACCARD:
                hits += 1
                if hits >= threshold_pairs:
                    return True
    return False


def _mark_weak_turns(window: list[dict[str, Any]], protected: Callable[[dict[str, Any]], bool] = lambda m: False,
                     cfg: dict[str, Any] | None = None) -> None:
    """Turns that stay as context but would teach a bad habit: to wait, to repeat, to guess a path, to describe a picture it cannot see.

    With `cfg` (#99) also: to plan at great length before a small step (`bloated_plan`: more thinking than
    `bloated_plan_think_chars` before less than `bloated_plan_max_action_chars` of answer and calls).
    """
    seen, last, pictures, blind, sees = "", set(), set(), False, False
    think_limit, act_limit = (cfg or {}).get("bloated_plan_think_chars"), (cfg or {}).get("bloated_plan_max_action_chars", 0)
    efficiency = (cfg or {}).get("efficiency") or {}
    readonly_budget = efficiency.get("readonly_think_chars")
    unteach_bash_writes = bool(efficiency.get("unteach_bash_file_writes"))
    gap = any(m["content"] == OMITTED for m in window)
    for m in window:
        calls = [c for c in m.get("tool_calls") or []]
        if m["role"] == "user":
            blind, sees = bool(USER_IMAGE_RE.search(m["content"])), False
        elif m["role"] == "tool":
            # With the picture itself in the example, the turn after it is what the set is to teach (#99)
            blind |= not m.get("images") and (m["tool_call_id"] in pictures or PICTURE_CLEARED in m["content"]
                                              or bool(PICTURE_RESULT_RE.search(m["content"])))
            sees |= bool(m.get("images"))
        else:
            keys = {json.dumps(c["function"], sort_keys=True) for c in calls}
            # A call of the last turn is repeated only until this turn changes something: a file read again after
            # the turn wrote it anew (a second screenshot) shows something else (#99)
            unchanged = list(itertools.takewhile(lambda c: _is_readonly_call(c) or json.dumps(c["function"], sort_keys=True) in last, calls))
            repeated = any(json.dumps(c["function"], sort_keys=True) in last for c in unchanged)
            paths = [str(v) for c in calls if c["function"]["name"] in READ_TOOLS for v in c["function"]["arguments"].values()
                     if isinstance(v, str) and re.search(r"[\\/]", v) and not PICTURE_RE.search(v)
                     and not _is_ephemeral_path(v)]  # a script names its own screenshots (#72); scratch paths are not guesses
            guessed = any(re.split(r"[\\/]", p)[-1].lower() not in seen for p in paths)
            if gap:  # it may have learned of a file in the steps that are gone
                named = {n.lower() for c in calls
                         if c["function"]["name"] not in WRITE_TOOLS and not _is_shell_write(c)
                         and not any(_is_ephemeral_path(v) for v in _strings(c["function"]["arguments"]))
                         for n in FILE_NAME_RE.findall(json.dumps(c["function"]["arguments"], ensure_ascii=False)[:2000])}
                guessed |= any(n not in seen for n in named)
            waits = not calls and _is_waiting(m["content"])
            handback = any(c["function"]["name"] == "SubagentHandback" for c in calls) and "subagenthandback" not in seen
            polling = any(
                c["function"]["name"] in SHELL_TOOLS
                and any(POLL_CMD_RE.search(str(c["function"]["arguments"].get(k, ""))[:500]) for k in ("command", "cmd", "CommandLine"))
                for c in calls
            )
            internal_path = any(CLAUDE_INTERNAL_PATH_RE.search(p) for c in calls for p in _strings(c["function"]["arguments"]))
            visual_claim = not sees and bool(VISUAL_CLAIM_RE.search(m["content"] + "\n" + (m.get("reasoning_content") or "")))
            thinking = (m.get("reasoning_content") or "").strip()
            parallel_read = len(calls) >= 2 and all(_is_readonly_call(c) for c in calls)
            picture_read = any(c["function"]["name"] in READ_TOOLS and any(PICTURE_RE.search(p) for p in _strings(c["function"]["arguments"]) if len(p) < 400) for c in calls)
            if readonly_budget is not None:
                # v5 efficiency policy: a routine read-only call must not be preceded by a long essay, whether or not
                # the turn also carries visible text and whether or not its teacher is otherwise protected.
                bloated_readonly = (
                    bool(calls) and not parallel_read and not picture_read and bool(thinking) and len(thinking) > int(readonly_budget)
                    and all(_is_readonly_call(c) for c in calls)
                )
            else:
                bloated_readonly = (
                    not protected(m) and not m["content"].strip() and bool(calls) and len(thinking) > BLOAT_THINK_CHARS
                    and all(_is_readonly_call(c) for c in calls)
                )
            restated_loop = _has_restated_paragraph(thinking)
            bash_file_hack = unteach_bash_writes and any(
                (c["function"]["name"] in SHELL_TOOLS or c["function"]["name"] == "PowerShell")
                and any(BASH_FILE_HACK_RE.search(str(c["function"]["arguments"].get(k, "")))
                        for k in ("command", "cmd", "CommandLine"))
                for c in calls
            )
            acted = len(m["content"]) + sum(len(json.dumps(c["function"]["arguments"], ensure_ascii=False)) for c in calls)
            bloated_plan = bool(think_limit) and len(thinking) > think_limit and acted < act_limit
            dumped = json.dumps(m, ensure_ascii=False)
            weak = {"blind_picture": blind, "guessed_path": guessed, "waiting": waits, "handback": handback, "polling": polling,
                    "internal_path": internal_path, "visual_claim": visual_claim, "bloated_readonly": bloated_readonly,
                    "bash_file_hack": bash_file_hack,
                    "restated_loop": restated_loop, "repeated_call": repeated,
                    "masked": MASK_RE.search(dumped) or FERNET_RE.search(dumped),
                    "bloated_plan": bloated_plan}
            if any(weak.values()):
                m.setdefault("failed", next(reason for reason, found in weak.items() if found))
            # Blind applies only to the turn immediately reacting to a cleared image, not permanently to all later code turns.
            blind = sees = False
            last = set() if m.get("failed") and not keys & last else keys  # to try a failed call again is not to repeat it
            pictures |= {c["id"] for c in calls if c["function"]["name"] == "view_image" or (
                c["function"]["name"] in READ_TOOLS and any(PICTURE_RE.search(p) for p in _strings(c["function"]["arguments"]) if len(p) < 400))}
        seen += _shown(m).lower()


def _is_check(fn: dict[str, Any]) -> bool:
    """A call that runs tests, a build or a linter."""
    return bool(VERIFY_RE.search(json.dumps(fn["arguments"], ensure_ascii=False)))


def _call_was_wrong(fn: dict[str, Any] | None, failure: str) -> bool:
    """A failure is the call's fault unless it is a check whose output shows the problem it found (#36).

    A check that did not run (a missing command, script or path, a harness denial) stays the call's fault.
    """
    return fn is None or not _is_check(fn) or not CHECK_FAILURE_RE.search(failure) or bool(CHECK_BROKEN_RE.search(failure))


def _with_known_results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop tool results whose call is not there, and mark each call that its result shows was wrong as failed."""
    called, kept = set(), []
    calls = {c["id"]: c["function"] for m in messages for c in m.get("tool_calls") or []}
    broken = {m["tool_call_id"] for m in messages
              if _is_error(m) and _call_was_wrong(calls.get(m["tool_call_id"]), _tool_text(m["content"]))}
    for m in messages:
        called.update(c["id"] for c in m.get("tool_calls") or [])
        if m["role"] != "tool" or m["tool_call_id"] in called:
            failed = any(c["id"] in broken for c in m.get("tool_calls") or [])
            kept.append({"failed": "bad_call"} | m if failed else m)
    return kept


def _lead(messages: list[dict[str, Any]], anchor: int | None, i: int) -> list[dict[str, Any]] | None:
    """What a short request ("do it all") refers to: the last full request and the reply that came right before."""
    if anchor is None or i == 0 or messages[i - 1]["role"] != "assistant":
        return None
    if any(m["role"] == "user" for m in messages[anchor + 1:i]):
        return None  # other requests came in between, so the first one no longer says what is meant
    reply = messages[i - 1]
    return None if reply.get("tool_calls") or not reply["content"] else [messages[anchor], reply]


def _cut_middle(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit * 3 // 4] + CUT + text[-(limit // 4):]


def _context_thinking_fill(m: dict[str, Any]) -> str:
    """A minimal action-grounded thought for a non-taught context turn whose log recorded no thinking.

    Qwen4's template renders missing reasoning_content as an empty <think></think>, and empty blocks in history
    teach the model to skip thinking (vLLM #72149). This text is context only: the turn stays train=False.
    """
    names = [c["function"]["name"] for c in m.get("tool_calls") or []]
    if names:
        return f"Next I will call the {', '.join(names)} tool."
    return "Next I will reply with the verified result."


def _shortened(m: dict[str, Any], limit: int, quoted: Iterable[str] = (), room: int = 0) -> dict[str, Any]:
    """An old call without the middle of its long arguments, such as the file it wrote.

    The lines that an edit of this example quotes stay, up to `room` characters: the file that a later edit changes is
    often one that an old call wrote, and without them the edit is not taught (`blind_edit`, #99).
    """
    def cut(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: cut(x) for k, x in v.items()}
        if isinstance(v, list):
            return [cut(x) for x in v]
        return (_cut_around(v, quoted, limit, room=room) or _cut_middle(v, limit)) if isinstance(v, str) else v

    out = m
    if m.get("reasoning_content") and len(m["reasoning_content"]) > limit:
        # Cut, not cleared (#110): cleared, 69% of the context turns of v4 stood before a taught turn as `<think></think>`
        out = out | {"reasoning_content": _cut_middle(m["reasoning_content"], limit)}
    if not out.get("tool_calls"):
        return out
    return out | {"tool_calls": [c | {"function": c["function"] | {"arguments": cut(c["function"]["arguments"])}} for c in out["tool_calls"]]}


def _short_request(messages: list[dict[str, Any]], limit: int, count: Count) -> list[dict[str, Any]]:
    """The request of a long task with its middle cut out, so that the steps after it still fit (#73)."""
    size, cut = max(len(m["content"]) for m in messages), messages
    while count(cut) > limit and size > MIN_REQUEST_CHARS:
        size = size * 3 // 4
        cut = [m | {"content": _cut_middle(m["content"], size)} for m in messages]
    return cut


def _one_turn_each(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join an announcement with the call that follows it: trained apart, the first would teach to announce and stop."""
    joined: list[dict[str, Any]] = []
    for m in messages:
        last = joined[-1] if joined else None
        if last and last["role"] == m["role"] == "assistant" and not last.get("tool_calls"):
            if _is_waiting(last["content"]):
                joined[-1] = m
            elif last.get("model") != m.get("model"):  # each is judged by its own model (#74), and the first only announces
                joined[-1] = {"failed": "model_switch"} | last
                joined.append(m)
            else:
                both = {key: "\n\n".join(x[key] for x in (last, m) if x.get(key)) for key in ("content", "reasoning_content")}
                joined[-1] = m | both | ({"context_only": True} if last.get("context_only") else {})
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
            m.setdefault("failed", "blind_edit")
        shown += _shown(m)


def _mark_unread_words(window: list[dict[str, Any]]) -> None:
    """A turn that writes a word found only in the removed middle of the result it answers states what it has not read (#96)."""
    shown, gone = "", set()
    for m in window:
        if m["role"] == "tool":
            gone |= set(m.get("cut_words") or ())
        else:
            if m["role"] == "assistant" and any(w not in shown for w in gone):
                m.setdefault("failed", "truncated_context")
            gone = set()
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


def _slice(messages: list[dict[str, Any]], use: str, rules: dict[str, Any], source: str = "") -> str:
    if use == "language_only":
        return "language"
    assistants = [m for m in messages if m["role"] == "assistant"]
    thinking = [m.get("reasoning_content") or "" for m in assistants]
    if not any(m.get("tool_calls") for m in assistants):
        if source == "gemini_enterprise" and max(map(len, thinking), default=0) > rules["examples"]["planning_min_chars"]:
            return "planning"
        return "reasoning" if any(thinking) else "trivial"
    errors = [i for i, m in enumerate(messages) if _is_error(m)]
    if errors and any(m["role"] == "assistant" for m in messages[errors[0]:]):
        return "recovery"
    return "planning" if max(map(len, thinking)) > rules["examples"]["planning_min_chars"] else "tool"


def _mark_policy_breaks(messages: list[dict[str, Any]], source: str, rules: dict[str, Any], model: str) -> list[dict[str, Any]]:
    """A turn in a language its source must not teach stays as context; the turns around it are still taught (#73)."""
    prompt, marked = "", []
    for m in messages:
        if m["role"] == "user":
            prompt = m["content"]
        elif m["role"] == "assistant":
            reports = [c["function"]["arguments"].get("message", "") for c in m.get("tool_calls") or []
                       if c["function"]["name"] == "SubagentHandback" and isinstance(c["function"]["arguments"], dict)]
            text = "\n".join(t for t in (m["content"], *reports) if isinstance(t, str) and t)
            writer = m.get("model", model)
            # _clean() removes thinking that is not taught, so a leak in it does not cost the answer (#86)
            thinking = (m.get("reasoning_content") or "") if _teaches_thinking(writer, rules["examples"]) else ""
            if _refused(source, writer, rules):  # per turn, as a session may change its model (#74, #77)
                m = {"failed": "model_denied"} | m
            elif norm.should_drop_thai_prose(source, text, rules, model=writer) or norm.has_cjk_leakage(f"{thinking}\n{text}", prompt, rules):
                m = {"failed": "policy"} | m
        marked.append(m)
    return marked


def _model_in(model: str | None, patterns: Iterable[str]) -> bool:
    name = (model or "").strip().lower()
    return any(fnmatch.fnmatch(name, str(p).lower()) for p in patterns)


def _refused(source: str, model: str | None, rules: dict[str, Any]) -> str | None:
    """Why nothing of this source or this model is taught, whichever way it comes in (#77); None when it may be."""
    listed = rules.get("sources", {}).get(source)
    if listed is not None and listed.get("enabled") is False:
        return "source_disabled"
    return "model_denied" if _model_in(model, rules.get("global_model_denylist") or []) else None


def _teaches_thinking(model: str | None, cfg: dict[str, Any]) -> bool:
    """Whether the thinking of this model is taught (examples.thinking_models, #86). Without the rule, every model's is.

    Any other model is language data: its prose answers are taught without thinking, its tool use is not taught.
    """
    allowed = cfg.get("thinking_models")
    return allowed is None or _model_in(model, allowed)


def _is_protected_model(model: str | None, cfg: dict[str, Any]) -> bool:
    """A teacher in examples.protected_models: exempt from the per-prompt limit, the session share and the single-step cap.

    Since #80 it is under `max_examples_per_session` like every model, so its sessions are no longer kept whole.
    """
    return _model_in(model, cfg.get("protected_models") or [])


def build_examples(record: dict[str, Any], rules: dict[str, Any], count: Count, catalog: Catalog | None = None,
                   outcomes: Counter | None = None) -> list[dict[str, Any]]:
    """The examples of one session. `outcomes` counts, by model, `taught` or the reason why not for each assistant turn (#75).

    `taught` is counted before assemble() selects examples.
    """
    cfg, meta = rules["examples"], record["metadata"]
    outcomes = Counter() if outcomes is None else outcomes
    if _refused(meta["source"], None, rules):  # 02 drops such a session, but an older or a remote export may hold it (#77)
        outcomes.update((m.get("model", meta["model"]), "source_disabled") for m in record["messages"] if m["role"] == "assistant")
        return []
    if cfg.get("exclude_benchmark") and _is_benchmark_messages(record.get("messages") or []):
        outcomes.update((m.get("model", meta["model"]), "benchmark_excluded") for m in record["messages"] if m["role"] == "assistant")
        return []
    raw_messages = record.get("messages") or []
    benchmark_pack = detect_benchmark_pack(raw_messages)
    benchmark_row = _is_benchmark_messages(raw_messages)
    benchmark_meta: dict[str, Any] = {}
    if benchmark_row or benchmark_pack:
        if not benchmark_pack:
            benchmark_pack = "other-benchmark"
        benchmark_effort, benchmark_evidence = infer_effort(
            raw_messages, meta, benchmark_pack=benchmark_pack,
        )
        benchmark_meta = {
            "source_kind": "benchmark",
            "benchmark_pack": benchmark_pack,
            "source_effort": benchmark_effort,
            "effort": benchmark_effort,
            "effort_evidence": benchmark_evidence,
        }
    keep_images = cfg.get("keep_images") or 0
    source_msgs = _with_known_results(_one_turn_each(_portable(
        _with_pictures(_strip_harness_control_notices(record["messages"]), keep_images), meta["source"], rules
    )))
    source_msgs = _mark_policy_breaks(source_msgs, meta["source"], rules, meta["model"])
    if not source_msgs or meta.get("training_use") == "language_only" and (
            len(_request(source_msgs[0]["content"])) < cfg["min_anchor_chars"] or any(FLATTERY_RE.search(m["content"]) for m in source_msgs[1:])):
        outcomes.update((m.get("model", meta["model"]), "not_a_task") for m in source_msgs if m["role"] == "assistant")
        return []
    outcome = {k: "not_reached" for k, m in enumerate(source_msgs) if m["role"] == "assistant"}  # until a window shows it
    known = (catalog or {}).get(meta["source"]) if meta.get("training_use", "full") == "full" else None
    session = _session_id_from_messages(record.get("messages") or [])
    use = meta.get("training_use", "full")
    rename = _pseudonyms(session, rules)
    count_text = count

    def count(messages: list[dict[str, Any]], tools: list | None = None, effort: str = "off") -> int:
        """Tokens of the text, and of the pictures that an example of these messages keeps."""
        return count_text(messages, tools, effort) + _picture_tokens(messages, keep_images)

    def hide(text: str) -> str:
        for pattern, mask in PERSONAL_RES:
            text = pattern.sub(mask, text)
        return rename(text)

    edits: dict[str, list[int]] = {}  # the text that an edit replaces -> the turns that replace it
    for k, m in enumerate(source_msgs):
        for t in _edited(m):
            edits.setdefault(t, []).append(k)
    as_shown = {t: json.loads(hide(json.dumps(t, ensure_ascii=False))) for t in edits}
    quoted = list(as_shown.values())
    shown = [_shown(m) for m in source_msgs] if quoted else []

    def quoted_after(k: int) -> list[str]:
        """What the edits after `k` replace, the nearest edit first: one result has room for the lines of only some (#99)."""
        later = [(next((at for at in turns if at > k), None), t) for t, turns in edits.items()]
        return [as_shown[t] for at, t in sorted((x for x in later if x[0] is not None), key=lambda x: x[0])]

    clean_cache: dict[tuple[int, bool, tuple[str, ...]], dict[str, Any]] = {}

    def clean(m: dict[str, Any]) -> dict[str, Any]:
        return _clean(m, meta["source"], rules, hide, quoted, meta["model"])

    def used_after(k: int) -> list[str]:
        """The words of READ_WORD_RE in the turn that answers the tool result at `k`."""
        turn = next((source_msgs[n] for n in range(k + 1, len(source_msgs)) if source_msgs[n]["role"] != "tool"), None)
        if turn is None or turn["role"] != "assistant":
            return []
        return READ_WORD_RE.findall(hide("\n".join([turn.get("reasoning_content") or "", _shown(turn)])))

    def clean_at(k: int, cleared: bool = False, first: tuple[str, ...] = ()) -> dict[str, Any]:
        """The message at `k`. `first`: what the edits of the example that shows it replace; their lines come before others'."""
        msg = {key: v for key, v in source_msgs[k].items() if key != "images"} | {"content": CLEARED} if cleared else source_msgs[k]
        long = msg["role"] == "tool" and len(msg["content"]) > cfg["max_tool_result_chars"]
        key = (k, cleared, first if long else ())
        cached = clean_cache.get(key)
        if cached is None:
            lines = list(dict.fromkeys([*first, *quoted_after(k)])) if long else ()
            cached = clean_cache[key] = _clean(msg, meta["source"], rules, hide, lines, meta["model"], used_after(k) if long else ())
        return dict(cached)

    full = [k for k, m in enumerate(source_msgs) if m["role"] == "user" and not _is_notice(m["content"])
            and (k == 0 or len(_request(m["content"])) >= cfg["min_anchor_chars"])]
    examples, i, anchor = [], 0, None

    def history(end: int) -> list[dict[str, Any]] | None:
        """The task so far, for an example that goes on in the middle: all of its calls, and only the results still needed."""
        start = max((k for k in full if k < end), default=None)
        if start is None:
            return None
        results = [k for k in range(start, end) if source_msgs[k]["role"] == "tool"]
        needed = list(dict.fromkeys(t for m in source_msgs[end:end + 40] for t in _edited(m)))
        kept, kept_room = tuple(as_shown[t] for t in needed), cfg["max_tool_result_chars"]
        # The results of the turn before `end` are what the turn at `end` answers, however many calls that turn made (#96)
        answered = max((k for k in range(start, end) if source_msgs[k]["role"] == "assistant"), default=end)
        old = {k for k in results[:-cfg["keep_results"]]
               if k < answered and not any(t in (shown[k] if shown else _shown(source_msgs[k])) for t in needed)}
        recent = results[-cfg["keep_results"]] if len(results) > cfg["keep_results"] else start
        past = [clean_at(k, k in old, kept) for k in range(start, end)]
        past = [_shortened(m, cfg["max_old_argument_chars"], kept, kept_room) if start + n < recent - 1 else m for n, m in enumerate(past)]
        # What comes next may need more than half of the limit; one that needs all of it cannot be taught anyway
        left = cfg["max_tokens"] - count([clean_at(end)], _tools([clean_at(k) for k in range(start, end + 1)], known))
        room = min(cfg["max_tokens"] // 2, left) if left > 0 else cfg["max_tokens"] // 2

        def _fit_suffix(seq: list[dict[str, Any]], min_steps: int) -> list[dict[str, Any]] | None:
            t_idx = [n for n, m in enumerate(seq) if m["role"] == "assistant"]
            if len(t_idx) <= min_steps:
                return None
            hd = [*seq[:t_idx[0]], {"role": "user", "content": OMITTED}]
            avail = room - count(hd)
            if avail <= 0 or count(seq[t_idx[-min_steps]:]) > avail:
                return None
            lo, hi = 1, len(t_idx) - min_steps
            while lo < hi:
                mid = (lo + hi) // 2
                if count(seq[t_idx[mid]:]) <= avail:
                    hi = mid
                else:
                    lo = mid + 1
            return hd + seq[t_idx[lo]:]

        def _fitted(seq: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
            if count(seq) <= room:
                return seq
            fitted = _fit_suffix(seq, MIN_LATEST_STEPS)
            if fitted is not None:
                return fitted
            # Fallback: shorten ALL past tool arguments (including recent big Writes in context_only history) so long builds keep going.
            short = [_shortened(m, cfg["max_old_argument_chars"], kept, kept_room) for m in seq]
            return short if count(short) <= room else _fit_suffix(short, 1)

        fitted = _fitted(past)
        if fitted is not None:
            return fitted
        first_step = next((n for n, m in enumerate(past) if m["role"] == "assistant"), len(past))
        request = _short_request(past[:first_step], room // 2, count)
        return None if request == past[:first_step] else _fitted(request + past[first_step:])

    def writer(m: dict[str, Any]) -> str:
        return m.get("model", meta["model"])

    efficiency = cfg.get("efficiency") or {}
    rewritten_only = [str(x) for x in (efficiency.get("rewritten_only_models") or [])]
    forbid_empty = bool(efficiency.get("forbid_empty_thinking"))
    empty_policy = str(efficiency.get("empty_thinking_context")
                       or ("drop" if forbid_empty else "allow")).lower()

    def needs_rewrite(m: dict[str, Any]) -> bool:
        """A summarised-thinking teacher whose original narrator summary must not be taught (v5)."""
        return bool(rewritten_only) and _model_in(writer(m), rewritten_only) and bool((m.get("reasoning_content") or "").strip())

    def protected(m: dict[str, Any]) -> bool:
        return _is_protected_model(writer(m), cfg)

    def trainable(m: dict[str, Any], effort: str) -> bool:
        """Not the reply a short request refers to, not a failed action, and not a turn whose thinking the log lost."""
        if not (m["role"] == "assistant" and not m.get("context_only") and not m.get("failed")
                and not m.get("_context_fill")
                and bool(m["content"] or m.get("tool_calls"))):
            return False
        if needs_rewrite(m) and not m.get("v5_source"):
            return False
        return effort == "off" or bool(m.get("reasoning_content"))

    while i < len(source_msgs):
        first = source_msgs[i]
        resumed = first["role"] == "assistant"
        if not resumed and (first["role"] != "user" or _is_notice(first["content"])):
            i += 1
            continue
        lead: list[dict[str, Any]] | None = []
        if resumed:
            lead = history(i)  # None: nothing was asked yet, or the latest step is too long to show; a later turn may fit (#73)
            if lead is None and full and full[0] < i:
                outcome[i] = "over_token_limit"
        elif i == 0 or len(_request(first["content"])) >= cfg["min_anchor_chars"]:
            anchor = i
        else:
            lead = _lead(source_msgs, anchor, i)
        lead = lead if lead is None or resumed else [clean(m) for m in lead]
        if lead is None or (lead and count(lead) > cfg["max_tokens"] // 2):
            i += 1
            continue
        for m in lead:
            m["context_only"] = True
        window, size, end, seen, back = [], count_text(lead) if lead else 0, i, "", {}
        stop = next((k for k in full if k > i), len(source_msgs)) if resumed else len(source_msgs)  # the next task starts its own
        # The pictures that the first turn answers are the last things of the task so far, and must be among those kept
        answered = next((n for n, m in enumerate(reversed(lead)) if m["role"] == "assistant"), len(lead))
        pictures, sizes = sum(len(m.get("images") or ()) for m in lead[len(lead) - answered:]), _picture_sizes(lead)

        def picture_cost() -> int:
            return sum(sizes[max(len(sizes) - keep_images, 0):])

        while end < stop:
            m = clean_at(end)
            held = len(m.get("images") or ())
            if held and pictures and pictures + held > keep_images:  # the turns after a picture that is cleared are not
                break                                                # taught: a further example shows it and teaches them
            pictures += held
            sizes += _picture_sizes([m])
            size += count_text([m])
            if size + picture_cost() > cfg["max_tokens"]:
                if end in outcome:
                    outcome[end] = "over_token_limit"
                break
            for old in [] if resumed else _edited(source_msgs[end]):
                if old in seen or any(old in _shown(x) for _, pair in back.values() for x in pair):
                    continue
                at, pair = _call_that_showed(old, source_msgs[:i], shown[:i]) or (0, [])
                usable = [clean(m) for m in pair]
                if usable and size + count_text(usable) + picture_cost() <= cfg["max_tokens"] and any(k <= at for k in full):
                    back[pair[0]["tool_calls"][0]["id"]] = at, pair
                    size += count_text(usable)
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
            lead = [c for k in sorted(before) for c in map(clean, before[k])]
            for m in lead:
                m["context_only"] = True
        window = lead + window
        start, led = i, len(lead)
        _keep_latest_pictures(window, keep_images)
        _mark_blind_edits(window)
        _mark_unread_words(window)
        _mark_weak_turns(window, protected, cfg)

        # Fill empty non-taught context thinking before the token budget is checked, so the filler tokens are
        # counted and an example near max_tokens does not go over the limit after the trim loop. `_context_fill`
        # keeps a filled turn out of the loss; the marker is removed before the example is emitted.
        if empty_policy == "fill" and any(trainable(m, "high") for m in window):
            for m in window:
                if m["role"] == "assistant" and not (m.get("reasoning_content") or "").strip():
                    m["reasoning_content"] = _context_thinking_fill(m)
                    m["_context_fill"] = True

        for k, m in enumerate(window[led:], start):
            if m["role"] == "assistant" and not trainable(m, "high"):
                missing = "no_thinking" if _teaches_thinking(writer(m), cfg) else "thinking_not_taught"
                outcome[k] = m.get("failed") or ("policy" if m.get("context_only") else missing)
        cut = 0
        while window:
            effort = "high" if any(trainable(m, "high") for m in window) else "off"
            while len(window) > led and not trainable(window[-1], effort):  # an untrained tail is dead weight
                window.pop()
            for m in window:
                if m["role"] == "assistant":
                    m["train"] = trainable(m, effort)
            if len(window) <= led or count(window, _tools(window, known), effort) <= cfg["max_tokens"]:
                break
            window.pop()
            cut = start + len(window) - led
            outcome[cut] = "over_token_limit"
        found = len(window) - led
        # With nothing to teach before it, a turn that was cut off may still fit with less in front of it (#73)
        i = start + found if found > 0 else max(cut or end, start + 1)
        if found <= 0:
            continue
        for m in window:
            if m["role"] == "assistant":
                m["train"] = trainable(m, effort)
        trained_turns = [m for m in window if m.get("train", False)]
        substantial = sum(len(json.dumps(m, ensure_ascii=False)) for m in trained_turns) >= 2000
        taught = [k for k, m in enumerate(window[led:], start) if m.get("train")]
        # v5 efficiency policy. A summarised teacher's old narrator summary is never taught, so a window left
        # with no rewritten thinking must not fall back to "off" and teach the original summary anyway.
        if effort == "off" and any(m["role"] == "assistant" and needs_rewrite(m)
                                    and (m.get("reasoning_content") or "").strip() for m in window):
            outcome.update(dict.fromkeys(taught, "thinking_not_rewritten"))
            continue
        # Qwen4's template renders missing thinking as an empty <think></think>; with such a block in the context
        # the model learns to skip thinking (vLLM #72149: P(</think>) rises from 0.04% to 33-59%). In a
        # thinking-mode example every assistant context turn must carry non-empty thinking. `drop` rejects the
        # window; `fill` inserts a minimal action-grounded line into non-taught context turns (masked from loss).
        if effort != "off" and empty_policy in ("drop", "fill"):
            empties = [m for m in window
                       if m["role"] == "assistant" and not (m.get("reasoning_content") or "").strip()]
            if empties:
                if empty_policy == "drop" or any(m.get("train") for m in empties):
                    outcome.update(dict.fromkeys(taught, "empty_thinking_in_context"))
                    continue
                for m in empties:
                    m["reasoning_content"] = _context_thinking_fill(m)
        if resumed and len(trained_turns) < cfg["min_resumed_turns"] and not any(map(protected, trained_turns)) and not substantial:
            outcome.update(dict.fromkeys(taught, "too_few_turns"))
            continue  # too little to teach for this resumed window; keep scanning later windows (#37)
        model = Counter(map(writer, trained_turns)).most_common(1)[0][0]
        gears = cfg.get("effort_gears")
        if gears and effort != "off":  # the effort that the longest taught thought shows (#99); `high` when in between
            longest = max(trained_turns, key=lambda m: len(m["reasoning_content"]))
            if len(longest["reasoning_content"]) > gears["xhigh_above"] and _model_in(writer(longest), gears["xhigh_models"]):
                effort = "xhigh"
            elif len(longest["reasoning_content"]) < gears["low_below"]:
                effort = "low"
        window = _with_known_results(window)
        for m in window:
            for mark in ("context_only", "failed", "model", "cut_words", "_context_fill"):
                m.pop(mark, None)
        tools = _tools(window, known)
        kind, tokens = _slice(window, use, rules, meta["source"]), count(window, tools, effort)
        if tokens > cfg["max_tokens"]:
            # fail closed: a late count change must never emit an over-limit example
            outcome.update(dict.fromkeys(taught, "over_token_limit"))
            continue
        first_user = next((m["content"] for m in window if m["role"] == "user"), "")
        # The limit is for the answer: the tools declared for its source alone can exceed it (#79)
        if (kind == "trivial" and count(window, None, effort) > cfg["trivial_max_tokens"] or SKIP_PROMPT_RE.search(first_user)
                or meta["source"] == "qwen4-self" and TANK_PROMPT_RE.search(first_user)):
            outcome.update(dict.fromkeys(taught, "not_a_task"))
            continue
        outcome.update(dict.fromkeys(taught, "taught"))
        examples.append({
            "messages": window, "tools": tools, "reasoning_effort": effort,
            "metadata": {"source": meta["source"], "model": model, "session": session,
                         "weight": meta["model_weight"] if model == meta["model"] else norm.get_model_weight(meta["source"], model, rules),
                         "slice": kind,
                         "tokens": tokens} | benchmark_meta
                        | ({"opening": True} if start == 0 else {}),  # the first steps of a session (#99)
        })
    outcomes.update((writer(source_msgs[k]), reason) for k, reason in outcome.items())
    return examples


def _grams(e: dict[str, Any]) -> set[str]:
    """Pieces of what an example teaches first and of what it answers there."""
    at = next((i for i, m in enumerate(e["messages"]) if m.get("train")), None)
    if at is None:
        return set()
    m = e["messages"][at]
    parts = (e["messages"][at - 1]["content"], m["content"], json.dumps(m.get("tool_calls") or "", ensure_ascii=False))
    text = re.sub(r"\s+", " ", " ".join(p[:600] for p in parts)).lower()
    return {text[i:i + 5] for i in range(len(text) - 4)}


def _action_share(e: dict[str, Any]) -> float:
    """How many of the taught calls change a file or run a test: the steps that the logs hold least of."""
    calls = [c["function"] for m in e["messages"] if m.get("train") for c in m.get("tool_calls") or []]
    acts = [f["name"] in CHANGE_TOOLS or _is_check(f) for f in calls]
    return sum(acts) / max(len(acts), 1)


TOOL_SLICES = ("tool", "recovery", "planning")


def _taught_turn_count(e: dict[str, Any]) -> int:
    return sum(1 for m in e["messages"] if m["role"] == "assistant" and m.get("train"))


def _loops(e: dict[str, Any]) -> tuple[bool, bool]:
    """Whether the taught calls edit and then verify, and whether they do so after a tool failed (#27)."""
    first_error: int | None = None
    edit_positions: list[int] = []
    verify_positions: list[int] = []
    for idx, m in enumerate(e["messages"]):
        if _is_error(m) and first_error is None:
            first_error = idx
        elif m["role"] == "assistant" and m.get("train"):
            for c in m.get("tool_calls") or []:
                fn = c["function"]
                if fn["name"] in CHANGE_TOOLS:
                    edit_positions.append(idx)
                if _is_check(fn):
                    verify_positions.append(idx)
    has_edit_verify = bool(edit_positions and verify_positions and max(verify_positions) > min(edit_positions))
    has_error_fix_verify = bool(
        first_error is not None and any(
            ei > first_error and any(vi > ei for vi in verify_positions) for ei in edit_positions
        )
    )
    return has_edit_verify, has_error_fix_verify


def _post_error_turns(e: dict[str, Any]) -> int:
    """Taught turns that answer a failed tool result: the reaction to feedback the logs hold least of."""
    failed, n = False, 0
    for m in e["messages"]:
        if m["role"] == "tool":
            failed |= _is_error(m)
        else:
            if m["role"] == "assistant" and m.get("train") and failed:
                n += 1
            failed = False
    return n


LARGE_WRITE = 3000  # characters in the arguments of one call that changes a file


def _thinking_turns(e: dict[str, Any]) -> tuple[int, int]:
    """Taught turns of an example with thinking, and those of them that write a large file (#47).

    Base Qwen4 thinks longest before a large write; only these turns show a short thought followed by one at effort "high".
    """
    if e["reasoning_effort"] == "off":
        return 0, 0
    taught = [m for m in e["messages"] if m["role"] == "assistant" and m.get("train")]
    return len(taught), sum(any(c["function"]["name"] in CHANGE_TOOLS and len(json.dumps(c["function"]["arguments"], ensure_ascii=False)) >= LARGE_WRITE
                                for c in m.get("tool_calls") or []) for m in taught)


def _loop_rank(e: dict[str, Any]) -> int:
    """0: it edits then verifies (error->fix->verify included), 1: it reacts to a failure, 2: neither (#33).

    Lower is taken first among the multi-step, or among the single-step, candidates of a slice.

    The order comes before the weighted shuffle, so the loop boosts of _example_weight only break ties within a rank.
    """
    return 0 if _loops(e)[0] else 1 if _post_error_turns(e) else 2


def _example_weight(e: dict[str, Any], cfg: dict[str, Any]) -> float:
    """Sampling weight favouring ordered edit->verify / error->fix->verify loops and 3+ taught steps (#27)."""
    base = e["metadata"]["weight"] * (1 + cfg["action_boost"] * _action_share(e))
    has_edit_verify, has_error_fix_verify = _loops(e)
    bonus = 0.0
    if has_error_fix_verify:
        bonus += cfg.get("error_fix_verify_boost", 6.0)
    elif has_edit_verify:
        bonus += cfg.get("edit_verify_boost", 4.0)
    if _taught_turn_count(e) >= 3:
        bonus += cfg.get("multistep_boost", 2.0)
    return max(base * (1.0 + bonus), 1e-6)


def _taught_chars(e: dict[str, Any], shell_limit: int | None = None) -> int:
    """How much an example teaches: the characters of the thinking, answer and calls of its taught turns.

    A call counts by its name and arguments; its id and the field names around them are not what the turn teaches.
    With `shell_limit`, a call of a shell tool counts for at most that many characters of arguments.
    """
    def size(c: dict[str, Any]) -> int:
        chars = len(json.dumps(c["function"]["arguments"], ensure_ascii=False))
        return min(chars, shell_limit) if shell_limit and c["function"]["name"] in (*SHELL_TOOLS, "PowerShell") else chars

    return sum(len(m.get("reasoning_content") or "") + len(m.get("content") or "")
               + sum(len(c["function"]["name"]) + size(c) for c in m.get("tool_calls") or [])
               for m in e["messages"] if m["role"] == "assistant" and m.get("train"))


LEFT_OUT = ("thinking_not_taught", "tool_without_thinking", "teaches_too_little", "over_session_limit")


def _worth_their_size(pool: list[dict[str, Any]], cfg: dict[str, Any],
                      metrics: dict[str, Any] | None = None) -> tuple[list, dict[str, int]]:
    """The pool without the tool-use examples that the rules of #80 and #86 leave out, and how many each rule left out.

    If `metrics` is given, it is updated in place with `mega_cap_hits` and `density_drops`.
    """
    def per_token(e: dict[str, Any]) -> float:
        return _taught_chars(e) / max(e["metadata"]["tokens"], 1)

    def order(e: dict[str, Any]) -> tuple[bool, float]:
        """Sorts a session's examples: its opening one first, then by what each teaches for its size (#99).

        A script written into a shell call counts for `max_density_call_chars` here: it is long, and teaches the one call.
        """
        return not e["metadata"].get("opening"), -_taught_chars(e, cfg.get("max_density_call_chars")) / max(e["metadata"]["tokens"], 1)

    left: dict[int, str] = {}  # id of an example that is left out -> the rule that left it out
    sessions: dict[str, list] = {}
    for e in pool:
        if e["metadata"]["slice"] not in TOOL_SLICES:
            continue
        if not _teaches_thinking(e["metadata"].get("model"), cfg):
            left[id(e)] = "thinking_not_taught"  # #86: such a model is language data, so its tool use is not taught either
        elif cfg.get("tool_slices_need_thinking") and e["reasoning_effort"] == "off":
            left[id(e)] = "tool_without_thinking"
        elif per_token(e) < (cfg.get("min_taught_chars_per_token") or 0):
            left[id(e)] = "teaches_too_little"
        else:
            sessions.setdefault(e["metadata"]["session"], []).append(e)
    mega_limits = cfg.get("mega_examples_per_session") or {}
    default_limit = cfg.get("max_examples_per_session")
    mega_cap_hits = 0
    for session, examples in sessions.items():
        limit = mega_limits.get(session, default_limit)
        if limit:
            dropped = sorted(examples, key=order)[int(limit):]
            left.update((id(e), "over_session_limit") for e in dropped)
            if session in mega_limits:
                mega_cap_hits += len(dropped)
    if metrics is not None:
        metrics["mega_cap_hits"] = mega_cap_hits
        metrics["density_drops"] = sum(1 for v in left.values() if v == "teaches_too_little")
    return [e for e in pool if id(e) not in left], dict.fromkeys(LEFT_OUT, 0) | Counter(left.values())


def assemble(pool: list[dict[str, Any]], rules: dict[str, Any]) -> tuple[list, list, dict[str, Any]]:
    """Weighted sampling without replacement up to each slice's token target, then a split by session.

    Tool-use examples first pass _worth_their_size(): thinking, enough taught text for their size, a limit per session (#80).
    Examples with thinking are all kept, because they are the scarce kind (subject to single-step cap in tool slices).
    A slice named in `high_pass_share` keeps them only up to that share of its target: most reactions to a failed call
    have no recorded thinking, and a slice filled before them teaches none (#41).
    Examples without it then fill what is left of each target, up to `max_off_share` of all tokens, starting with the
    emptiest slice.
    """
    cfg = rules["examples"]
    metrics: dict[str, Any] = {}
    openings: dict[str, set[str]] = {}
    for e in pool:
        if e["metadata"].get("opening"):
            first_user = next(
                (str(m.get("content") or "") for m in e.get("messages") or [] if m.get("role") == "user"), ""
            )
            openings.setdefault(str(e["metadata"]["session"]), set()).add(
                hashlib.sha256(first_user.encode()).hexdigest()
            )
    metrics["session_key_collisions"] = sum(1 for v in openings.values() if len(v) > 1)
    pool, left_out = _worth_their_size(pool, cfg, metrics)
    rng = random.Random(cfg["seed"])
    shuffled = sorted(pool, key=lambda e: rng.random() ** (1 / _example_weight(e, cfg)), reverse=True)
    targets = {name: int(cfg["target_tokens"] * share) for name, share in cfg["slice_shares"].items()}
    min_examples = cfg.get("slice_min_examples") or {}
    max_single = cfg.get("max_single_step_share")
    bounds = cfg.get("high_pass_share") or {}
    if any(not 0 <= share <= 1 for share in bounds.values()):
        raise ValueError(f"high_pass_share must be between 0 and 1: {bounds}")
    high_room = {name: share * targets[name] for name, share in bounds.items() if name in targets}
    passed_over: dict[str, list] = {name: [] for name in high_room}

    def density(e: dict[str, Any]) -> float:
        """Taught reactions to a failed call per token, in a bounded slice; elsewhere the weighted order stands."""
        return _post_error_turns(e) / max(e["metadata"]["tokens"], 1) if e["metadata"]["slice"] in high_room else 0.0
    taken: dict[str, list] = {name: [] for name in targets}

    room = {e["metadata"]["session"]: cfg.get("max_session_share", 1.0) * cfg["target_tokens"] for e in pool}
    max_per_prompt = cfg.get("max_examples_per_prompt")
    prompt_counts: dict[str, int] = {}

    def _is_protected(e: dict[str, Any]) -> bool:
        return _is_protected_model((e.get("metadata") or {}).get("model"), cfg)

    def _opening_prompt_key(e: dict[str, Any]) -> str:
        for m in e.get("messages") or []:
            if m.get("role") == "user":
                # The whole request: a preamble that a harness puts in front of every request is not the request (#80)
                return re.sub(r"\W+", " ", str(m.get("content") or "").lower()).strip()
        return ""

    grams: list[set[str]] = []

    def fits(e: dict[str, Any]) -> bool:
        """Not a near copy of an example already taken, within per-prompt cap (#40), and not too much of one session."""
        protected = _is_protected(e)
        # A long task is limited per session (#80); two sessions with one opening are a repeat only where no tool is used
        pkey = "" if e["metadata"]["slice"] in TOOL_SLICES else _opening_prompt_key(e)
        if not protected and max_per_prompt and pkey and prompt_counts.get(pkey, 0) >= max_per_prompt:
            return False
        new = _grams(e)
        if new and any(len(new & g) > cfg["max_overlap"] * len(new | g) for g in grams if len(new) < 2 * len(g) < 4 * len(new)):
            return False
        if not protected and room[e["metadata"]["session"]] - e["metadata"]["tokens"] < 0:
            return False
        grams.append(new)
        if not protected:
            room[e["metadata"]["session"]] -= e["metadata"]["tokens"]
        if pkey:
            prompt_counts[pkey] = prompt_counts.get(pkey, 0) + 1
        return True

    def tokens(examples: list) -> int:
        return sum(e["metadata"]["tokens"] for e in examples)

    def single_step_allowed(name: str, e: dict[str, Any]) -> bool:
        if _is_protected(e) or _taught_turn_count(e) > 1 or name not in TOOL_SLICES or max_single is None or max_single >= 1.0:
            return True
        cur = taken[name]
        multi_cnt = sum(1 for x in cur if _taught_turn_count(x) > 1)
        if multi_cnt == 0:
            return True
        single_cnt = len(cur) - multi_cnt
        return (single_cnt + 1) / (len(cur) + 1) <= max_single

    # Pass 1 (high-effort): multi-step first so single-step cap has accurate multi-step counts
    high_candidates = [e for e in shuffled if e["reasoning_effort"] != "off" and e["metadata"]["slice"] in taken]
    high_candidates.sort(key=lambda e: (e["metadata"]["slice"] in TOOL_SLICES and _taught_turn_count(e) <= 1, _loop_rank(e),
                                        -density(e)))
    for e in high_candidates:
        name = e["metadata"]["slice"]
        if high_room.get(name, math.inf) < e["metadata"]["tokens"]:
            passed_over[name].append(e)
            continue
        if single_step_allowed(name, e) and fits(e):
            taken[name].append(e)
            if name in high_room:
                high_room[name] -= e["metadata"]["tokens"]

    def fill_off(name: str, budget: float) -> int:
        size, added = tokens(taken[name]), 0
        cands = [e for e in shuffled if e["metadata"]["slice"] == name and e["reasoning_effort"] == "off"]
        if name in TOOL_SLICES:
            # multi-step first, as in the high pass, so the single-step cap counts right; loops lead within each (#33)
            cands.sort(key=lambda e: (_taught_turn_count(e) <= 1, _loop_rank(e), -density(e)))
        for e in cands:
            if size + added >= targets[name] or added + e["metadata"]["tokens"] > budget:
                break
            if not single_step_allowed(name, e):
                continue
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
    for name, waiting in passed_over.items():  # too few examples without thinking came: the slice takes its own back
        size = tokens(taken[name])
        for e in waiting:
            if size >= targets[name]:
                break
            if single_step_allowed(name, e) and fits(e):
                taken[name].append(e)
                size += e["metadata"]["tokens"]
    slices = {}
    for name, ex in taken.items():
        info: dict[str, Any] = {
            "examples": len(ex), "tokens": tokens(ex), "target_tokens": targets[name],
            "short_by": max(0, targets[name] - tokens(ex)),
        }
        if name in min_examples:
            info["min_examples"] = min_examples[name]
            info["examples_short_by"] = max(0, min_examples[name] - len(ex))
        slices[name] = info
    picked = [e for ex in taken.values() for e in ex]

    # Keep both same-session AND same-opening-prompt examples in the same split (#40).
    parent: dict[str, str] = {}

    def _find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    def _union(a: str, b: str) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for e in picked:
        skey = f"s:{e['metadata']['session']}"
        parent.setdefault(skey, skey)
        pkey = _opening_prompt_key(e)
        if pkey:
            pk = f"p:{pkey}"
            parent.setdefault(pk, pk)
            _union(skey, pk)

    rewritten_val_seed = cfg.get("rewritten_validation_seed")
    rewritten_roots = {
        _find(f"s:{e['metadata']['session']}")
        for e in picked
        if any(m.get("v5_source") for m in e["messages"] if m["role"] == "assistant")
    } if rewritten_val_seed is not None else set()

    def held_out(e: dict[str, Any]) -> bool:
        root = _find(f"s:{e['metadata']['session']}")
        seed = rewritten_val_seed if root in rewritten_roots else cfg["seed"]
        digest = hashlib.sha256(f"{seed}:{root}".encode()).hexdigest()
        return int(digest[:8], 16) / 2**32 < cfg["validation_share"]

    rng.shuffle(picked)
    train, val = [e for e in picked if not held_out(e)], [e for e in picked if held_out(e)]
    by_source = Counter()
    for e in picked:
        by_source[e["metadata"]["source"]] += e["metadata"]["tokens"]
    loops = [_loops(e) for e in picked]
    prompts = Counter(_opening_prompt_key(e) for e in picked if _opening_prompt_key(e))
    selected = {"edit_verify": sum(a for a, _ in loops), "error_fix_verify": sum(b for _, b in loops),
                "post_error_turns": sum(map(_post_error_turns, picked)), "taught_turns": sum(map(_taught_turn_count, picked)),
                "largest_same_prompt": max(prompts.values(), default=0),
                "thinking_turns": sum(_thinking_turns(e)[0] for e in picked),
                "thinking_large_writes": sum(_thinking_turns(e)[1] for e in picked)}
    metrics["images_kept"] = sum(1 for e in train + val if any(m.get("images") for m in e["messages"]))
    return train, val, {"slices": slices, "tokens_by_source": dict(by_source), "off_share": round(off / max(high + off, 1), 3),
                        "train": len(train), "validation": len(val), "selected": selected, "left_out": left_out,
                        "metrics": metrics}


GIVEN_FIELDS = ("source", "session", "slice", "weight")  # what assemble() reads from an example's metadata


def _prompt_key(e: dict[str, Any]) -> bytes:
    """What an example is asked, and which calls it saw answered, without the answers or the results' text.

    A rewrite keeps it: a backfill changes only the thinking, and fitting under `max_tokens` shortens old results.
    """
    asked = [m["tool_call_id"] if m["role"] == "tool" else m for m in e["messages"] if m["role"] != "assistant"]
    return hashlib.sha256(json.dumps(asked, sort_keys=True, ensure_ascii=False).encode()).digest()


def _is_complete(e: dict[str, Any], rules: dict[str, Any]) -> bool:
    """Has everything assemble() and the manifest read, which build_examples() always writes."""
    meta = e.get("metadata") or {}
    if not e.get("messages") or not e.get("reasoning_effort") or any(meta.get(k) is None for k in GIVEN_FIELDS):
        return False
    return meta["slice"] in rules["examples"]["slice_shares"] and all(
        "train" in m for m in e["messages"] if m["role"] == "assistant")


def merge_examples(pool: list[dict[str, Any]], given: Iterable[dict[str, Any]], rules: dict[str, Any],
                   count: Count) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Examples built elsewhere, such as a thinking backfill, join the pool (#19).

    One whose prompt and tool results match a pool example replaces it, whatever that example's effort; the first given
    example for a prompt wins. Tokens are counted again, because the producer's count may be stale. A given example whose
    text holds a template control tag is refused and the pool example kept: it skipped _clean(), which escapes them (#32).
    """
    at = {_prompt_key(e): i for i, e in enumerate(pool)}
    merged = list(pool)
    counts = dict.fromkeys(("replaced", "added", "duplicate", "over_cap", "invalid", "template_tag", "thinking_not_taught"), 0)
    taken: set[bytes] = set()
    for e in given:
        if not _is_complete(e, rules):
            counts["invalid"] += 1
            continue
        meta = e["metadata"]
        model = str(meta.get("model") or "").strip().lower()
        if _refused(meta["source"], model, rules):
            counts["invalid"] += 1
            continue
        text = json.dumps(e["messages"], ensure_ascii=False)
        if CONTROL_RE.search(text) or TEMPLATE_TAG_RE.search(text):  # _clean() escapes these, but a given example skips it (#32)
            counts["template_tag"] += 1
            continue
        # _clean() removes this thinking, but a given example skips it (#86)
        if any(m.get("reasoning_content") and not _teaches_thinking(m.get("model", model), rules["examples"]) for m in e["messages"]):
            counts["thinking_not_taught"] += 1
            continue
        key = _prompt_key(e)
        if key in taken:
            counts["duplicate"] += 1
            continue
        tokens = count(e["messages"], e.get("tools"), e["reasoning_effort"])
        if tokens > rules["examples"]["max_tokens"]:
            counts["over_cap"] += 1
            continue
        taken.add(key)
        e = {**e, "metadata": {**e["metadata"], "tokens": tokens}}
        if key in at:
            merged[at[key]] = e
            counts["replaced"] += 1
        else:
            merged.append(e)
            counts["added"] += 1
    return merged, counts


def describe_inputs(sessions: list[Path], examples: list[Path]) -> list[dict[str, Any]]:
    """What a build read, so that it can be told apart from a build of other files (#23)."""
    def one(path: Path, kind: str) -> dict[str, Any]:
        stat = path.stat()
        when = datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"path": str(path), "kind": kind, "bytes": stat.st_size, "modified_utc": when}
    return [one(p, "sessions") for p in sessions] + [one(p, "examples") for p in examples]


CODE_FOLDERS = ("scripts", "configs", "train")  # what builds a set: the stages, their rules, and the trainer's count of a picture


def describe_code(root: Path = ROOT) -> dict[str, Any]:
    """The commit of the code that builds a set, and whether a tracked file of CODE_FOLDERS differed from it (#99); None where git cannot say."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False).stdout.strip()
    try:
        commit = git("rev-parse", "HEAD") or None
        return {"code_commit": commit, "code_dirty": bool(git("status", "--porcelain", "--untracked-files=no", "--", *CODE_FOLDERS)) if commit else None}
    except OSError:  # no git on this machine: the set is still built
        return {"code_commit": None, "code_dirty": None}


def resolve_rubric_version(examples: list[dict[str, Any]], explicit: str | None = None) -> tuple[str | None, list[str]]:
    """Record the frozen rubric version from the CLI or a single selected-example version."""
    versions = sorted({
        str((e.get("metadata") or {}).get("rubric_version") or "").strip()
        for e in examples
    } - {""})
    if explicit and str(explicit).strip():
        chosen = str(explicit).strip()
        if chosen != RUBRIC_VERSION:
            raise ValueError(f"--rubric-version {chosen!r} is not {RUBRIC_VERSION!r}")
        if versions and any(version != chosen for version in versions):
            raise ValueError(
                f"--rubric-version {chosen!r} conflicts with selected examples' rubric_version(s) {versions}"
            )
        return chosen, versions
    if len(versions) > 1:
        raise ValueError(f"selected examples have mixed rubric_version values: {versions}")
    if versions and versions[0] != RUBRIC_VERSION:
        raise ValueError(f"selected examples have unknown rubric_version {versions[0]!r}; expected {RUBRIC_VERSION!r}")
    return (versions[0] if versions else None), versions


def validate_rubric_metadata(examples: list[dict[str, Any]], *, expected_version: str | None = None) -> dict[str, int]:
    """Count selected examples that do not satisfy the frozen rubric metadata contract."""
    counts = {
        "behavior_tags_missing_selected": 0,
        "behavior_tags_invalid_selected": 0,
        "primary_behavior_invalid_selected": 0,
        "keep_reason_missing_selected": 0,
        "evidence_spans_missing_selected": 0,
        "rubric_version_missing_selected": 0,
        "rubric_version_mismatch_selected": 0,
    }
    for example in examples:
        meta = example.get("metadata") or {}
        raw_tags = meta.get("behavior_tags")
        if not raw_tags:
            counts["behavior_tags_missing_selected"] += 1
        else:
            try:
                tags = normalize_behavior_tags(raw_tags)
            except ValueError:
                counts["behavior_tags_invalid_selected"] += 1
            else:
                try:
                    validate_primary_behavior(meta.get("primary_behavior"), tags)
                except ValueError:
                    counts["primary_behavior_invalid_selected"] += 1
        if not str(meta.get("keep_reason") or "").strip():
            counts["keep_reason_missing_selected"] += 1
        spans = meta.get("evidence_spans")
        if not isinstance(spans, list) or not spans or any(not isinstance(s, str) or not s.strip() for s in spans):
            counts["evidence_spans_missing_selected"] += 1
        version = str(meta.get("rubric_version") or "").strip()
        if not version:
            counts["rubric_version_missing_selected"] += 1
        elif expected_version and version != expected_version:
            counts["rubric_version_mismatch_selected"] += 1
    return counts


def qwen4_counter(folder: Path) -> Count:
    tok = chat_mask.load_tokenizer(folder)  # the files of the dataset check and of the training run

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


def _catalog(paths: list[Path], keep: int, rules: dict[str, Any]) -> Catalog:
    """Each source's most used tools, with every parameter that the logs show for them."""
    uses: dict[str, Counter] = defaultdict(Counter)
    params: dict[tuple[str, str], Counter] = defaultdict(Counter)
    kinds: dict[tuple[str, str, str], dict[str, str]] = {}
    for path in paths:
        with path.open(encoding="utf-8") as f:
            for record in map(json.loads, f):
                source = record["metadata"]["source"]
                for m in _portable(record["messages"], source, rules):
                    if m.get("failed"):
                        continue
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


def _build_line(line: str) -> tuple[list[dict[str, Any]], Counter]:
    outcomes: Counter = Counter()
    return build_examples(json.loads(line), _worker["rules"], _worker["count"], _worker["catalog"], outcomes), outcomes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", type=Path, nargs="+")
    ap.add_argument("--tokenizer", type=Path, required=True, help="folder with tokenizer.json and chat_template.jinja")
    ap.add_argument("--config", type=Path, default=norm.DEFAULT_CONFIG_PATH)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed")
    ap.add_argument("--pool", type=Path, help="also write every example that was available to choose from")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--examples", type=Path, action="append", default=[],
                    help="already-built examples (jsonl); each replaces the pool example it rewrites (#19)")
    ap.add_argument("--rubric-version", default=None,
                    help="frozen raw-selection rubric version recorded in manifest (e.g. coder-behavior-rubric-v1.12-2026-12-30)")
    ap.add_argument("--require-rubric-metadata", action="store_true",
                    help="fail closed unless every selected example has behavior_tags and the same rubric_version")
    args = ap.parse_args()
    rules = load_rules(args.config)

    catalog = _catalog(args.inputs, rules["examples"]["declared_tools"], rules)
    pool, seen, outcomes = [], set(), Counter()
    with ProcessPoolExecutor(args.workers, initializer=_start_worker, initargs=(args.config, args.tokenizer, catalog)) as workers:
        for path in args.inputs:
            with path.open(encoding="utf-8") as f:
                for examples, counted in workers.map(_build_line, f, chunksize=1):
                    outcomes.update(counted)
                    for e in examples:
                        key = hashlib.sha256(json.dumps(e["messages"], sort_keys=True).encode()).digest()
                        if key not in seen:
                            seen.add(key)
                            pool.append(e)
    example_counts = None
    if args.examples:
        given = (json.loads(line) for path in args.examples for line in norm._iter_jsonl_lines(path))
        pool, example_counts = merge_examples(pool, given, rules, qwen4_counter(args.tokenizer))
    if args.pool:
        args.pool.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in pool), encoding="utf-8", newline="\n")
    train, val, manifest = assemble(pool, rules)
    available = defaultdict(lambda: {"examples": 0, "tokens": 0})
    for e in pool:
        available[e["metadata"]["slice"]]["examples"] += 1
        available[e["metadata"]["slice"]]["tokens"] += e["metadata"]["tokens"]
    turns = [m["train"] for e in train for m in e["messages"] if m["role"] == "assistant"]
    if example_counts is not None:
        manifest["examples_input"] = example_counts
    manifest["inputs"] = describe_inputs(args.inputs, args.examples)
    turn_outcomes: dict[str, dict[str, int]] = defaultdict(dict)
    for (model, reason), n in outcomes.most_common():
        turn_outcomes[model][reason] = n
    manifest.update(turn_outcomes=turn_outcomes, available=available, trained_turns=sum(turns), untrained_turns=len(turns) - sum(turns),
                    effort=dict(Counter(e["reasoning_effort"] for e in train)),
                    rules_sha256=hashlib.sha256(args.config.read_bytes()).hexdigest(), **describe_code())
    selected = train + val
    try:
        rubric_version, rubric_versions = resolve_rubric_version(selected, args.rubric_version)
    except ValueError as exc:
        raise SystemExit(str(exc))
    metadata_counts = validate_rubric_metadata(selected, expected_version=rubric_version)
    if args.require_rubric_metadata:
        if not rubric_version:
            raise SystemExit("--require-rubric-metadata requires a resolved rubric version")
        failures = {key: value for key, value in metadata_counts.items() if value}
        if failures:
            raise SystemExit(
                f"--require-rubric-metadata: selected examples fail rubric checks: {failures}"
            )
    rubric_document = None
    if rubric_version:
        try:
            rubric_document = load_rubric_document()
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc))
    manifest["rubric_version"] = rubric_version
    manifest["rubric_document"] = rubric_document
    manifest["rubric_versions_selected"] = rubric_versions
    manifest.update(metadata_counts)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("val", val)):
        with (args.out / f"{name}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in rows)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
