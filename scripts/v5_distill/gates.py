"""Stage 3A Tier 1 Deterministic Quality Gates (0 ms) & Non-EN/CJK Script Detection.

Implements every deterministic gate specified in the v5 PRD:
- Substance floor (NO upper length cap)
- Anti-copy check (word Jaccard < 0.95 for longer Stage 1; exact short copies <= 400 chars allowed)
- Zero summarizer progress lines & repeated 2-word narrator prefix runs
- Zero loops / mental code simulation (4-gram ratio, self-check markers,
  paragraph Jaccard, exact sentence repeats, brainstorming list-enumeration loop,
  and zero fenced code blocks)
- Zero prompt / meta leakage
- Context-aware non-EN / CJK script detection (flags unexpected scripts for
  LLM self-review instead of blindly stripping/hard-rejecting)
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.repetition import sentence_repeats

# Progress lines emitted by thinking summarizers (ellipsis OR pure status sentences ending in '.')
ELLIPSIS_PROGRESS_RE = re.compile(
    r"^(?:Still \w+ing|Writing)\b(?:(?![.!?][ \t])[^\n])*(?:\.\.\.|\u2026)[ \t]*(?:\n+|\Z)",
    re.MULTILINE,
)
PERIOD_STATUS_LINE_RE = re.compile(
    r"^(?:Still (?:writing|working on|building|setting up|laying out|placing|wiring|listing)|Writing)\b[^\n]{0,180}\.[ \t]*$",
    re.MULTILINE,
)

# Common 2-word narrator openers seen in consecutive-paragraph runs
NARRATOR_PREFIX_RE = re.compile(
    r"^(now i'm|still \w+ing|i'm \w+ing|writing (?:the|out))\b",
    re.IGNORECASE,
)

# Self-check / hesitation markers (mirrors #72 with 1,000-char floor)
SELF_CHECK_RE = re.compile(
    r"\b(?:wait\s*[,!.?—]|hold on\b|actually,\s*let me\b|let me double[- ]check\b|let me reconsider\b|hmm\b|wait a second\b|on second thought\b)",
    re.IGNORECASE,
)

# Meta / prompt-leakage tokens that must NEVER appear inside rewritten `<think>`
META_LEAK_RE = re.compile(
    r"\b(?:stage\s*1\s+(?:reasoning|notes?|points?|reference|output|prompt|draft|text|analysis)|"
    r"(?:above|given|original)\s+stage\s*1|key_points|above\s+reference|reference\s+rationale|brief\s+decision\s+notes|"
    r"decision\s+notes\s+above|teacher\s+model|student\s+model|rewrit(?:e|ing)\s+the\s+thinking|"
    r"summarized\s+thinking|rubric\s+score|claude\s+code|claude(?!\s+glass\b))\b",
    re.IGNORECASE,
)

FENCED_CODE_RE = re.compile(r"```")

# Single special tokens of the Qwen4 chat template: taught inside thinking they end or break a turn (03 marks such a turn `template_tag`)
TEMPLATE_TAG_RE = re.compile(r"</?(?:think|tool_call|tool_response)>|<\|[^|>\s]{1,40}\|>")
# Broken URL fragments from the pre-#141/#148 02 redactor: legacy placeholders
# (`http<REPO>`, `ttp<REPO>`) or truncated/full root expansion (`httpC:/work.com`,
# `tpD:/projects.com`). A selected/built dataset must contain none (#148).
# `03_filter_rebalance._pseudonyms` repairs these exact matches in place.
REPO_PATH_ROOTS = ("C:/work", "D:/projects", "C:/dev", "E:/src")
_REPO_PATH_ROOT_PATTERN = "|".join(re.escape(root) for root in REPO_PATH_ROOTS)
BROKEN_URL_FRAGMENT_RE = re.compile(
    r"(?i:https?)<REPO>"
    r"|(?:(?<![A-Za-z0-9])|(?<=\\[rnt]))(?:htt|ttp|tp|p)<REPO>"
    rf"|(?i:https?)(?:{_REPO_PATH_ROOT_PATTERN})"
    rf"|(?:(?<![A-Za-z0-9])|(?<=\\[rnt]))(?:htt|ttp|tp|p)(?:{_REPO_PATH_ROOT_PATTERN})",
)
# What only the Stage 2 prompt says: its `###` headings and the wording of its retry part. Measured 2026-12-28: no accepted
# rewrite of 2,068 matches, and 7 of the 2,614 second attempts do. "the draft" alone is left out: 13 accepted rewrites use it.
PROMPT_SCAFFOLD_RE = re.compile(
    r"^[ \t]{0,3}#{2,6}[ \t]+\S|\b(?:revision required|engineering foundation|required (?:key )?points|failed review|gate failed|previous draft)\b",
    re.IGNORECASE | re.MULTILINE,
)
# The floor follows the length of the Stage 1 text up to here; a longer Stage 1 text does not make a complete rewrite short.
TOO_SHORT_FLOOR_CAP = 180
# Routine steps are where Qwen4-35B-A3B spends most of its wasted reasoning tokens (DSH logs: p90 5,687 chars
# before a read-only call). Cap only routine action kinds; complex edits and recovery keep progressive depth.
ROUTINE_ACTION_MAX_CHARS: dict[str, int] = {"inspect": 700, "command": 2500}
BULLET_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$")
DISMISSAL_BULLET_RE = re.compile(r"\?\s*(?:No|Yes|Maybe|Skip|Nope|Not really)\.?\s*$", re.IGNORECASE)


def broken_url_fragments(text: str) -> list[str]:
    """Return malformed GitHub URL fragments that must not survive into training data (#148)."""
    return BROKEN_URL_FRAGMENT_RE.findall(text or "")


# Script detectors for context-aware non-EN / CJK self-review
SCRIPT_RES: dict[str, re.Pattern[str]] = {
    "han_cjk": re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF]+"),
    "kana_jp": re.compile(r"[\u3040-\u30FF]+"),
    "hangul_kr": re.compile(r"[\uAC00-\uD7AF\u1100-\u11FF]+"),
    "thai": re.compile(r"[\u0E00-\u0E7F]+"),
    "vietnamese": re.compile(r"[\u1EA0-\u1EF9]+"),
    "cyrillic": re.compile(r"[\u0400-\u04FF]+"),
    "arabic": re.compile(r"[\u0600-\u06FF]+"),
}

WORD_RE = re.compile(r"[A-Za-z0-9_]+|[\u0E00-\u0E7F]+")

# Deterministic 0ms Unseen-Symbol / Magic-Symbol Grounding Gate patterns
BACKTICK_SYM_RE = re.compile(r"`([A-Za-z0-9_./:-]{3,80})`")
FILE_PATH_SYM_RE = re.compile(
    r"(?<![A-Za-z0-9_/.-])(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:py|pyi|ts|tsx|js|jsx|mjs|cjs|cu|cuh|cpp|cc|c|h|hpp|rs|go|java|json|jsonl|ya?ml|toml|md|sh|ps1|css|html|sql)\b"
)
SNAKE_OR_CAMEL_RE = re.compile(
    r"\b(?:[a-z][a-z0-9]*(?:_[a-z0-9]+)+|[a-z]{2,}[A-Z][A-Za-z0-9]{2,})\b"
)
LINE_NUM_CITE_RE = re.compile(r"\blines?\s+(\d{1,5})\b", re.IGNORECASE)

COMMON_CS_ALLOWLIST: frozenset[str] = frozenset(
    {
        "true", "false", "none", "null", "nan", "inf", "utf-8", "utf8", "ascii", "json", "jsonl", "yaml", "toml",
        "http", "https", "html", "css", "sql", "cli", "api", "url", "uri", "dom", "svg", "png", "jpg", "jpeg",
        "eof", "oom", "vram", "gpu", "cpu", "ram", "cuda", "pytorch", "numpy", "pytest", "unittest", "pip", "npm",
        "git", "bash", "powershell", "stdin", "stdout", "stderr", "exit_code", "return_code", "non_zero", "dry_run",
        "read_only", "snake_case", "camelCase", "edge_case", "off_by_one", "fast_path", "hot_path", "type_error",
        "value_error", "key_error", "index_error", "runtime_error", "syntax_error", "import_error", "attribute_error",
        "file_not_found", "out_of_bounds", "null_pointer", "race_condition", "deadlock", "stack_trace", "unit_test",
        "test_case", "tool_call", "tool_calls", "tool_result", "file_path", "old_string", "new_string",
        "IndexError", "TypeError", "ValueError", "KeyError", "RuntimeError", "AssertionError", "AttributeError",
        "FileNotFoundError", "ImportError", "ModuleNotFoundError", "SyntaxError", "ZeroDivisionError",
        "PermissionError", "TimeoutError", "OSError", "IOError", "MemoryError", "NotImplementedError",
        "OutOfMemoryError", "PyTorch", "NumPy", "TypeScript", "JavaScript", "PowerShell", "GitHub", "OpenAI",
    }
)
_COMMON_CS_LOWER: frozenset[str] = frozenset(w.lower() for w in COMMON_CS_ALLOWLIST)


@dataclass
class UnseenSymbolResult:
    flagged: bool = False
    unseen_symbols: list[str] = field(default_factory=list)
    unseen_paths: list[str] = field(default_factory=list)
    unseen_line_numbers: list[str] = field(default_factory=list)

    @property
    def all_unseen(self) -> list[str]:
        return self.unseen_paths + self.unseen_symbols + self.unseen_line_numbers


def detect_unseen_symbols(
    think_text: str,
    causal_history_text: str,
    action_text: str,
) -> UnseenSymbolResult:
    """0 ms Deterministic Grounding Gate: flag symbols, file paths, or line numbers cited in
    `think_text` that NEVER appeared in causal history `[1..t-1]` or outgoing `action_t`.

    Prevents subtle "magic symbol" clairvoyance (e.g., citing `validateSession` or `line 42`
    before reading `auth.ts`).
    """
    res = UnseenSymbolResult()
    if not think_text or not think_text.strip():
        return res

    ground = f"{causal_history_text or ''}\n{action_text or ''}"
    ground_low = ground.lower()

    def _is_grounded(tok: str) -> bool:
        t = tok.strip().strip(".,:;()[]{}\"'")
        if not t or len(t) < 3:
            return True
        tl = t.lower()
        if tl in _COMMON_CS_LOWER:
            return True
        if tl in ground_low:
            return True
        # For dotted/slashed paths, check basename or tail segment if full path was relative
        if "/" in tl:
            base = tl.rsplit("/", 1)[-1]
            if len(base) >= 4 and base in ground_low:
                return True
        if "." in tl and not FILE_PATH_SYM_RE.fullmatch(t):
            # e.g. `obj.method` where both `obj` and `method` appear separately in ground
            parts = [p for p in tl.split(".") if len(p) >= 3]
            if parts and all(p in ground_low for p in parts):
                return True
        return False

    seen_paths: set[str] = set()
    for m in FILE_PATH_SYM_RE.finditer(think_text):
        fp = m.group(0)
        if fp.lower() not in seen_paths and not _is_grounded(fp):
            seen_paths.add(fp.lower())
            res.unseen_paths.append(fp)

    seen_syms: set[str] = set()
    # 1) Backticked technical identifiers
    for m in BACKTICK_SYM_RE.finditer(think_text):
        raw = m.group(1).strip()
        if " " in raw or raw.startswith(("-", "--")):
            continue
        if FILE_PATH_SYM_RE.fullmatch(raw):
            continue
        # Only check code-like tokens (underscore, camelCase, dot, colon, or >= 5 chars with digits)
        if not ("_" in raw or re.search(r"[a-z][A-Z]", raw) or "." in raw or "::" in raw):
            continue
        if raw.lower() not in seen_syms and not _is_grounded(raw):
            seen_syms.add(raw.lower())
            res.unseen_symbols.append(raw)

    # 2) Bare snake_case / camelCase identifiers of length >= 6
    for m in SNAKE_OR_CAMEL_RE.finditer(think_text):
        sym = m.group(0)
        if len(sym) < 6:
            continue
        if sym.lower() not in seen_syms and not _is_grounded(sym):
            seen_syms.add(sym.lower())
            res.unseen_symbols.append(sym)

    # 3) Explicit line-number citations (`line 42`) whose number never appears in ground
    seen_lines: set[str] = set()
    for m in LINE_NUM_CITE_RE.finditer(think_text):
        num = m.group(1)
        if num in seen_lines:
            continue
        if not re.search(rf"(?<!\d){re.escape(num)}(?!\d)", ground):
            seen_lines.add(num)
            res.unseen_line_numbers.append(f"line {num}")

    res.flagged = bool(res.unseen_paths or res.unseen_symbols or res.unseen_line_numbers)
    return res


@dataclass
class ScriptDetectionResult:
    flagged: bool = False
    scripts: list[str] = field(default_factory=list)
    snippets: list[str] = field(default_factory=list)


@dataclass
class Tier1GateResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, float | int | bool] = field(default_factory=dict)


def tokenize_words(text: str) -> list[str]:
    return [w.lower() for w in WORD_RE.findall(text or "")]


def word_jaccard(a: str, b: str) -> float:
    sa = set(tokenize_words(a))
    sb = set(tokenize_words(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def unique_4gram_ratio(text: str) -> float:
    words = tokenize_words(text)
    if len(words) < 8:
        return 1.0
    grams = [tuple(words[i : i + 4]) for i in range(len(words) - 3)]
    return len(set(grams)) / len(grams)


def max_paragraph_jaccard(text: str, min_para_chars: int = 60) -> float:
    paras = [p.strip() for p in re.split(r"\n\s*\n+", text or "") if len(p.strip()) >= min_para_chars]
    if len(paras) < 2:
        return 0.0
    best = 0.0
    for i in range(len(paras)):
        for j in range(i + 1, min(len(paras), i + 8)):
            score = word_jaccard(paras[i], paras[j])
            if score > best:
                best = score
    return best


def max_narrator_prefix_run(text: str) -> tuple[int, str]:
    """Longest consecutive run of paragraphs sharing the same opening 2-word narrator prefix."""
    paras = [p.strip() for p in re.split(r"\n\s*\n+", text or "") if p.strip()]
    best_run = 0
    best_prefix = ""
    cur_run = 0
    cur_prefix = ""
    for p in paras:
        m = NARRATOR_PREFIX_RE.match(p)
        if not m:
            cur_run = 0
            cur_prefix = ""
            continue
        pref = re.sub(r"\s+", " ", m.group(1).lower()).strip()
        if pref == cur_prefix:
            cur_run += 1
        else:
            cur_prefix = pref
            cur_run = 1
        if cur_run > best_run:
            best_run = cur_run
            best_prefix = cur_prefix
    return best_run, best_prefix


def detect_list_enumeration_loop(text: str) -> tuple[bool, str]:
    """Detect brainstorming / bullet list-enumeration loops (e.g. '- Add a row of X? No.')."""
    lines = (text or "").splitlines()
    bullets: list[str] = []
    for ln in lines:
        m = BULLET_LINE_RE.match(ln)
        if m:
            bullets.append(m.group(1).strip())
    if len(bullets) < 3:
        return False, ""

    # Pattern 1: Rhetorical dismissal loop ("- Add X? No." repeated >= 3 times)
    dismissals = [b for b in bullets if DISMISSAL_BULLET_RE.search(b)]
    if len(dismissals) >= 3:
        return True, f"brainstorming_dismissal_loop ({len(dismissals)} '? No/Yes' bullets)"

    # Pattern 2: >= 4 consecutive bullets sharing the exact same first 3 normalized words
    stems = []
    for b in bullets:
        ws = tokenize_words(b)
        stems.append(" ".join(ws[:3]) if len(ws) >= 3 else " ".join(ws))
    run = 1
    for i in range(1, len(stems)):
        if stems[i] and stems[i] == stems[i - 1]:
            run += 1
            if run >= 4:
                return True, f"list_prefix_repetition_loop ({run} bullets starting with {stems[i]!r})"
        else:
            run = 1

    # Pattern 3: High pairwise Jaccard across >= 5 bullets
    if len(bullets) >= 5:
        dup_pairs = 0
        for i in range(len(bullets)):
            for j in range(i + 1, min(len(bullets), i + 6)):
                if word_jaccard(bullets[i], bullets[j]) >= 0.55:
                    dup_pairs += 1
        if dup_pairs >= 4:
            return True, f"list_template_loop ({dup_pairs} near-duplicate bullet pairs)"

    return False, ""


def detect_unexpected_scripts(text: str, expected_lang: str = "en") -> ScriptDetectionResult:
    """Detect Chinese or other non-EN scripts (preserving Thai when expected_lang == 'th').

    Does NOT hard-reject; returns flagged scripts & snippets for context-aware LLM self-review.
    """
    res = ScriptDetectionResult()
    if not text:
        return res

    allowed = {"thai"} if expected_lang.lower() == "th" else set()
    for script_name, pat in SCRIPT_RES.items():
        if script_name in allowed:
            continue
        matches = list(pat.finditer(text))
        if not matches:
            continue
        res.flagged = True
        res.scripts.append(script_name)
        for m in matches[:3]:
            s = max(0, m.start() - 25)
            e = min(len(text), m.end() + 25)
            res.snippets.append(f"[{script_name}] {text[s:e].replace(chr(10), ' ')}")
    return res


def run_tier1_gates(
    base_think: str,
    stage1_reasoning: str,
    expected_lang: str = "en",
    finish_reason: str = "",
    action_kind: str = "",
) -> Tier1GateResult:
    """Evaluate all Stage 3A deterministic gates on a candidate Base `<think>` block."""
    text = (base_think or "").strip()
    ref = (stage1_reasoning or "").strip()
    reasons: list[str] = []
    kind = (action_kind or "").strip().lower()

    # 1. Substance floor (explicitly NO fixed upper length cap; supports crisp 1-2 sentence inspect turns)
    if ref:
        min_chars = max(45, int(round(0.35 * len(ref))))
    else:
        min_chars = 80
    min_chars = min(min_chars, TOO_SHORT_FLOOR_CAP)
    if len(text) < min_chars:
        reasons.append(f"too_short ({len(text)} < floor {min_chars} chars)")

    # 2. Anti-copy check (only meaningful when stage1_reasoning is provided)
    jac = word_jaccard(text, ref) if ref else 0.0
    if ref and len(ref) > 400 and jac >= 0.95:
        reasons.append(f"verbatim_copy (word_jaccard={jac:.2f} >= 0.95)")

    # 2b. Routine-action efficiency cap (no cap for complex edit/write or error recovery)
    cap = ROUTINE_ACTION_MAX_CHARS.get(kind)
    if cap and len(text) > cap:
        reasons.append(f"overlong_for_routine_action ({len(text)} > {cap} chars for {kind})")

    # 3. Summarizer progress lines & repeated narrator prefix runs
    if ELLIPSIS_PROGRESS_RE.search(text) or PERIOD_STATUS_LINE_RE.search(text):
        reasons.append("summarizer_progress_line_detected")
    pref_run, pref_str = max_narrator_prefix_run(text)
    if pref_run >= 3:
        reasons.append(f"narrator_prefix_run ({pref_run} consecutive '{pref_str}' paragraphs)")

    # 4. Loops & mental code simulation
    u4 = unique_4gram_ratio(text)
    if len(text) >= 120 and u4 < 0.55:
        reasons.append(f"low_unique_4gram_ratio ({u4:.2f} < 0.55)")

    sc_count = len(SELF_CHECK_RE.findall(text))
    sc_per_1k = (sc_count * 1000.0) / max(1000, len(text))
    if sc_per_1k > 2.5:
        reasons.append(f"excessive_self_check_markers ({sc_per_1k:.2f}/1k > 2.5)")

    p_jac = max_paragraph_jaccard(text)
    if p_jac >= 0.45:
        reasons.append(f"duplicate_paragraphs (max_para_jaccard={p_jac:.2f} >= 0.45)")

    srep = sentence_repeats(text)
    if srep["top"] >= 3:
        reasons.append(f"exact_sentence_loop (top_repeat={srep['top']})")

    list_loop, list_reason = detect_list_enumeration_loop(text)
    if list_loop:
        reasons.append(list_reason)

    if FENCED_CODE_RE.search(text):
        reasons.append("fenced_code_block_in_thinking")

    # 5. Zero prompt / meta leakage
    meta_m = META_LEAK_RE.search(text)
    if meta_m:
        reasons.append(f"meta_or_brand_leak ({meta_m.group(0)!r})")
    tag_m = TEMPLATE_TAG_RE.search(text)
    if tag_m:
        reasons.append(f"template_tag ({tag_m.group(0)!r})")
    echo_m = PROMPT_SCAFFOLD_RE.search(text)
    if echo_m:
        reasons.append(f"prompt_scaffold_echo ({echo_m.group(0).strip()!r})")
    if finish_reason == "length":
        reasons.append("cut_at_token_cap (the output reached its token limit before it ended)")

    # 6. Thai preservation check for Thai turns
    if expected_lang.lower() == "th" and not SCRIPT_RES["thai"].search(text):
        reasons.append("missing_thai_on_thai_turn")

    metrics: dict[str, float | int | bool] = {
        "chars": len(text),
        "stage1_chars": len(ref),
        "word_jaccard_stage1": round(jac, 4),
        "unique_4gram_ratio": round(u4, 4),
        "self_check_per_1k": round(sc_per_1k, 4),
        "max_para_jaccard": round(p_jac, 4),
        "max_narrator_prefix_run": pref_run,
        "sentence_repeat_top": srep["top"],
        "list_enumeration_loop": list_loop,
        "routine_cap_chars": cap or 0,
    }
    return Tier1GateResult(passed=(len(reasons) == 0), reasons=reasons, metrics=metrics)
