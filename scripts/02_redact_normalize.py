#!/usr/bin/env python3
"""Read-only multi-source log redactor & Qwen4-compatible normalizer for MinosFT.

Reads the local teacher sources that configs/filter_rules.yaml enables (antigravity and claude; codex and opencode are
`enabled: false` since 2026-12-25):
  - Strictly read-only on source logs (SQLite opened with ?mode=ro; .zst via zstandard)
  - Redacts secrets (API keys, tokens, Bearer) and personal local paths
  - Deduplicates Claude Code streaming assistant chunks by message.id
  - Enforces configs/filter_rules.yaml: model allowlist/denylist, Gemini 4 tier weights,
    Thai Prose Source Policy (antigravity, and Fable 5.2 / Opus 5.6 by model), CJK leakage filter, progressive
    reasoning loop filter, redundant tool call filtering, base64/noise stripping, and
    20,000-char head_tail_errors tool_result truncation
  - Emits unified Qwen4-compatible JSONL + summary manifest JSON
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import fnmatch
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterator

import yaml
import zstandard as zstd

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "configs" / "filter_rules.yaml"
DEFAULT_OUT_PATH = Path(__file__).resolve().parents[1] / "data" / "interim" / "normalized.jsonl"
DEFAULT_MANIFEST_PATH = Path(__file__).resolve().parents[1] / "data" / "interim" / "manifest.json"

DEFAULT_SELF_CHECK_PATTERNS = [
    r"\bwait\b",
    r"\bactually\b",
    r"\bhold on\b",
    r"\bdouble[- ]?check\b",
    r"\bre[- ]?check\b",
    r"\bcheck again\b",
    r"\bwait a (?:second|moment)\b",
]

# Token start: a word boundary, or right after a literal \n, \r, \t, \f, \v, \x.. or \u003c in escaped text, or after
# the \b of a regular expression in quoted source, where the `b` hides the boundary (#88, #98)
_ESCAPED = r"(?<=\\[bnrtfv])|(?<=\\u[0-9a-fA-F]{4})|(?<=\\x[0-9a-fA-F]{2})"
_START = rf"(?:\b|{_ESCAPED})"
_VALUE = r"[A-Za-z0-9_\-+/=]"
_DOTTED = r"[A-Za-z0-9_\-+/=.:]"
_QUOTE = r"\\{0,4}[\"']?"
_SECRET_NAME = r"(?:(?:api|access|secret|private)[_-]?key|token(?:[_-]?value)?|secret|password|passwd)"
_OPAQUE_VALUE = rf"(?={_VALUE}*[0-9])(?={_VALUE}*[A-Za-z]){_VALUE}{{20,}}"

# Private key parts: a line start (with an optional line number from file-read tools) and the key markers
_KEY_LINE = r"(?:\s|\\+[nrt])*(?:\d{1,6}(?:\t|→|\\+t))?"
_KEY_BEGIN = r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----"
_KEY_END = r"-----END [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----"

# Joined into one pattern so long logs are scanned once
_TOKEN_FORMATS = [
    r"ghs_[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+",
    r"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}(?:\.[A-Za-z0-9_\-]*)?",
    r"sk-[A-Za-z0-9_\-]{10,}",
    r"[sr]k_(?:live|test)_[A-Za-z0-9]{16,}",
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"glpat-[A-Za-z0-9_\-]{20,}",
    r"npm_[A-Za-z0-9]{36}\b",
    r"AIza[0-9A-Za-z\-_]{20,}",
    r"(?:ya29\.[A-Za-z0-9_\-.]{20,}|GOCSPX-[A-Za-z0-9_\-]{20,}|1//0[A-Za-z0-9_\-]{20,})",
    r"hf_[A-Za-z0-9]{20,}",
    r"(?:xox[a-z]|xapp)-[0-9A-Za-z\-]{10,}",
    r"(?:AKIA|ASIA)[0-9A-Z]{16}\b",
]

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(_START + r"Bearer\s+(?=[A-Za-z\-._~+/]*[0-9]|[A-Za-z\-._~+/]{20})[A-Za-z0-9\-._~+/]{8,}=*", re.IGNORECASE), "Bearer [REDACTED]"),
    # Complete block. The lookahead finds key data once, so a missing END cannot cause backtracking.
    (
        re.compile(
            _KEY_BEGIN + r"(?=((?:(?!-----).){0,400}?[A-Za-z0-9+/]{24}))\1(?:(?!-----).){0,20000}" + _KEY_END,
            re.DOTALL,
        ),
        "[REDACTED]",
    ),
    # Block cut off before its END line
    (
        re.compile(
            _KEY_BEGIN + rf"(?:{_KEY_LINE}(?:Proc-Type|DEK-Info|Version|Comment): [^\n\\]{{1,100}}){{0,4}}"
            rf"(?:{_KEY_LINE}[A-Za-z0-9+/=]{{16,}})+(?:{_KEY_LINE}(?=[A-Za-z]*[0-9+/=])[A-Za-z0-9+/=]{{1,15}}(?=\s|\\|[\"']|$))?"
        ),
        "[REDACTED]",
    ),
    (re.compile(_START + "(?:" + "|".join(_TOKEN_FORMATS) + ")"), "[REDACTED]"),
    # user:password@host in a URL; template placeholders such as {password} or $PASS stay
    (re.compile(r"(://[^\s/:@\"'\\<>]{0,64}:)(?![\[{$%<])[^\s/?#@\"'\\<>]{1,128}@"), r"\1[REDACTED]@"),
    # Unknown formats: a long value with letters and digits, assigned to a secret-like name.
    # A trailing "(" or ".name" means the value is code, not a literal.
    (
        re.compile(
            rf"((?:{_SECRET_NAME}{_QUOTE}\s{{0,3}}(?::\s{{0,3}}[A-Za-z][\w.\[\] |]{{0,30}}=|[:=]|\\+u003d)\s{{0,3}}"
            rf"|--(?:[\w-]{{0,40}}-)?(?:token|api-key|secret|password)\s{{1,3}}){_QUOTE})"
            rf"(?:{_OPAQUE_VALUE}(?!{_VALUE}|\.\w|\()"
            # Dotted tokens need a long opaque part, so attribute access such as settings.auth.token stays
            rf"|(?<=[\"'=\s])(?!\w{{2,10}}://)(?={_DOTTED}*[A-Za-z0-9_\-]{{20}})(?={_DOTTED}*[0-9])"
            rf"(?={_DOTTED}*[A-Z])(?={_DOTTED}*[a-z]){_DOTTED}{{20,}}(?!{_DOTTED}|\())",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            rf"(?:{_ESCAPED}|(?<![\w.+\\-]))[\w.+-]{{1,64}}(?:\\{{1,8}}[rn]){{0,4}}"
            r"@(?:gmail|googlemail|hotmail|outlook|live|yahoo|icloud|proton|protonmail)\.(?:com|me|co\.th)\b",
            re.IGNORECASE,
        ),
        "<EMAIL>",
    ),
    # Institutional staff/student accounts (including HPC SSH logins), not just consumer webmail.
    (
        re.compile(
            rf"(?:{_ESCAPED}|(?<![\w.+\\-]))[\w.+-]{{1,64}}(?:\\{{1,8}}[rn]){{0,4}}"
            r"@(?:[A-Za-z0-9-]+\.)+(?:edu|ac|gov|mil|sch|nic|or|co|go|in)(?:\.[A-Za-z]{2,})?\b",
            re.IGNORECASE,
        ),
        "<EMAIL>",
    ),
]

SECRET_NAME_RE = re.compile(_SECRET_NAME + r"$", re.IGNORECASE)
OPAQUE_VALUE_RE = re.compile(rf"(?:Bearer\s+)?(?:{_OPAQUE_VALUE}|(?={_DOTTED}*[0-9])(?!\w{{2,10}}://){_DOTTED}{{20,}})")

# Personal local paths -> normalized placeholders with forward slashes (Windows drive letters and Git-Bash /c/... MSYS mounts, #98)
# Stop before escaped newline/tab sequences (\r, \n, \t) or quotes/whitespace so adjacent paths are never swallowed.
_PATH_TAIL = r"(?:(?:\\+(?!(?:r\\n|[rnt](?![A-Za-z0-9_])|[rnt](?=[A-Za-z]:)|[\"']))|/)[^\s\"'`<>|\\]+)*"
# A drive letter is a path token only; it must not be the last letter of a URL
# scheme (`ssh://`, `git://`, `https://`). Escaped newline/tab characters may
# precede an adjacent path in JSON text (`\r\nC:\...`).
_DRIVE_BOUNDARY = r"(?:(?<![A-Za-z0-9])|(?<=\\[rnt]))"
_DRIVE_LETTER = r"(?:" + _DRIVE_BOUNDARY + r"[A-Za-z]:|(?<![A-Za-z0-9.])/[A-Za-z])"
WIN_USER_PATH_RE = re.compile(
    _DRIVE_LETTER + r"[\\/]+Users[\\/]+[^\\/\s\"'`<>|:]+(" + _PATH_TAIL + r")",
    re.IGNORECASE,
)
POSIX_USER_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?<!<WORKSPACE>)/(?:Users|home)/[^/\s\"'`<>|:\\]+((?:/[^\s\"'`<>|:\\]+)*)"  # not the rest of a masked path
)
GITHUB_REPO_PATH_RE = re.compile(
    _DRIVE_LETTER + r"[\\/]+Github(" + _PATH_TAIL + r")",
    re.IGNORECASE,
)
VIRTUAL_LAN_IP_RE = re.compile(
    r"(?<![A-Za-z0-9.\-])26\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)\.(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![0-9.])"
)
VIET_DIACRITIC_RE = re.compile(
    r"[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0\u1EA0-\u1EF9]"
)
USER_SLUG_RE = re.compile(r"\b[A-Za-z]--Users-[A-Za-z0-9._-]+", re.IGNORECASE)
_LOCAL_USERNAME = Path.home().name
LOCAL_USER_RE: re.Pattern[str] | None = (
    re.compile(rf"{_START}{re.escape(_LOCAL_USERNAME)}\b", re.IGNORECASE)
    if _LOCAL_USERNAME and len(_LOCAL_USERNAME) >= 3
    else None
)

ANTIGRAVITY_META_TYPES = {
    "SYSTEM_MESSAGE",
    "CHECKPOINT",
    "CONVERSATION_HISTORY",
    "EPHEMERAL_MESSAGE",
    "TASK_BOUNDARY",
    "USER_INPUT",
    "USER_EXPLICIT",
    "PLANNER_RESPONSE",
}

# Older Antigravity logs have no `model` field, only this line in the user step
MODEL_SELECTION_RE = re.compile(r"`Model Selection` from [^\n]*?\bto ([A-Z][^\n]*?\))")
USER_REQUEST_RE = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.DOTALL)

ERROR_LINE_RE = re.compile(
    r"(?:error|exception|traceback|failed|assert|exit code [1-9]|errno|fatal)",
    re.IGNORECASE,
)


def load_rules(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    with open(config_path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def new_manifest_stats() -> dict[str, Any]:
    return {
        "files_scanned": Counter(),
        "records_emitted": Counter(),
        "language_only_records": Counter(),
        "turns_kept": Counter(),
        "turns_excluded_model": Counter(),
        "claude_deduped_chunks": 0,
        "dropped_noise_records": 0,
        "dropped_base64_blocks": 0,
        "extracted_images": 0,
        "skipped_excluded_files": 0,
        "dropped_thai_prose": Counter(),
        "dropped_cjk_leakage": 0,
        "untaught_cjk_leakage": 0,
        "dropped_redundant_loops": 0,
        "dropped_redundant_tool_calls": 0,
        "truncated_tool_results": 0,
        "redaction_hits": 0,
        "thinking_tiers": Counter(),
        "parse_errors": 0,
    }


def _norm_slashes(tail: str) -> str:
    if not tail:
        return ""
    return re.sub(r"/*\\[\\/]*", "/", tail)  # also a separator escaped for sed: `\/`


def redact_text(text: str) -> tuple[str, int]:
    """Redact API keys/tokens and normalize personal local filesystem paths."""
    if not text or not isinstance(text, str):
        return ("" if text is None else str(text)), 0

    hits = 0
    out = text

    for pat, repl in SECRET_PATTERNS:
        out, n = pat.subn(repl, out)
        hits += n

    for pat, mask in ((WIN_USER_PATH_RE, "<WORKSPACE>"), (POSIX_USER_PATH_RE, "<WORKSPACE>"), (GITHUB_REPO_PATH_RE, "<REPO>")):
        while True:  # in a list of paths (`a;b`, `a:b`, `s#a#b#`) the tail of a match holds the next path, so until none is left
            out, n = pat.subn(lambda m: mask + _norm_slashes(m.group(1)), out)
            if not n:
                break
            hits += n

    out, n = USER_SLUG_RE.subn("<WORKSPACE_SLUG>", out)
    hits += n

    out, n = VIRTUAL_LAN_IP_RE.subn("10.0.0.1", out)
    hits += n

    if LOCAL_USER_RE is not None:
        out, n = LOCAL_USER_RE.subn("<USER>", out)
        hits += n

    return out, hits


def _redact_obj(obj: Any) -> tuple[Any, int]:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        total = 0
        res = []
        for item in obj:
            cleaned, n = _redact_obj(item)
            total += n
            res.append(cleaned)
        return res, total
    if isinstance(obj, dict):
        total = 0
        res = {}
        for k, v in obj.items():
            key, n = redact_text(k)
            total += n
            unique, i = key, 2
            while unique in res:
                unique, i = f"{key}_{i}", i + 1
            if isinstance(v, str) and SECRET_NAME_RE.search(k) and OPAQUE_VALUE_RE.fullmatch(v):
                cleaned, n = "[REDACTED]", 1
            else:
                cleaned, n = _redact_obj(v)
            total += n
            res[unique] = cleaned
        return res, total
    return obj, 0


def _redact_arguments(args: Any) -> tuple[Any, int]:
    """Redact tool arguments, parsing a JSON string first so escapes stay intact and field names are seen."""
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            cleaned, hits = _redact_obj(parsed)
            return (json.dumps(cleaned, ensure_ascii=False) if hits else args), hits
    return _redact_obj(args)


def is_model_allowed(source: str, model: str | None, rules: dict[str, Any]) -> bool:
    if not model or not isinstance(model, str):
        return False
    m = model.strip().lower()
    if not m:
        return False

    for pat in rules.get("global_model_denylist", []):
        if fnmatch.fnmatch(m, str(pat).lower()):
            return False

    src_cfg = rules.get("sources", {}).get(source, {})
    if not src_cfg or src_cfg.get("enabled") is False:
        return False

    allowlist = src_cfg.get("model_allowlist") or src_cfg.get("allowed_models") or []
    if not allowlist:
        return False

    return any(fnmatch.fnmatch(m, str(pat).lower()) for pat in allowlist)


def is_language_only_model(source: str, model: str | None, rules: dict[str, Any]) -> bool:
    patterns = rules.get("language_policy", {}).get("language_only_models", {}).get(source) or []
    m = (model or "").strip().lower()
    return any(fnmatch.fnmatch(m, str(pat).lower()) for pat in patterns)


def get_model_weight(source: str, model: str | None, rules: dict[str, Any]) -> float:
    """Compute effective sample weight = source rebalance_weight * model tier weight."""
    src_cfg = rules.get("sources", {}).get(source, {})
    base_weight = float(src_cfg.get("rebalance_weight", 1.0))
    if not model:
        return base_weight

    m = model.strip().lower()
    tier_weights = src_cfg.get("model_weights") or {}
    for pat, w in tier_weights.items():
        if fnmatch.fnmatch(m, str(pat).lower()):
            return round(base_weight * float(w), 4)
    return round(base_weight, 4)


def analyze_thinking_quality(text: str | None, rules: dict[str, Any]) -> dict[str, Any]:
    if not text or not isinstance(text, str) or not text.strip():
        return {
            "char_count": 0,
            "self_check_hits": 0,
            "self_check_per_1k": 0.0,
            "unique_4gram_ratio": 1.0,
            "is_redundant_loop": False,
        }

    rq = rules.get("reasoning_quality", {})
    min_chars = int(rq.get("min_chars_for_loop_check", 300))
    max_markers = float(rq.get("max_self_check_markers_per_1k_chars", 2.5))
    min_ratio = float(rq.get("min_unique_4gram_ratio", 0.55))
    patterns = rq.get("self_check_patterns") or DEFAULT_SELF_CHECK_PATTERNS

    char_count = len(text)
    self_check_hits = sum(len(re.findall(pat, text, flags=re.IGNORECASE)) for pat in patterns)
    self_check_per_1k = (self_check_hits * 1000.0) / max(char_count, 1)

    words = re.findall(r"\w+", text.lower())
    if len(words) >= 4:
        grams = [tuple(words[i : i + 4]) for i in range(len(words) - 3)]
        unique_4gram_ratio = len(set(grams)) / len(grams)
    else:
        unique_4gram_ratio = 1.0

    is_redundant_loop = (char_count >= min_chars) and (
        (self_check_hits > max_markers * max(char_count / 1000, 1)) or (unique_4gram_ratio < min_ratio)
    )
    return {
        "char_count": char_count,
        "self_check_hits": self_check_hits,
        "self_check_per_1k": round(self_check_per_1k, 4),
        "unique_4gram_ratio": round(unique_4gram_ratio, 4),
        "is_redundant_loop": is_redundant_loop,
    }


def classify_thinking_tier(thinking_text: str | None) -> str:
    n = len((thinking_text or "").strip())
    if n < 50:
        return "trivial"
    if n <= 600:
        return "routine"
    return "deep"


def has_thai_text(text: str | None, rules: dict[str, Any]) -> bool:
    if not text:
        return False
    pat = rules.get("language_policy", {}).get("thai_script_regex", r"[\u0E00-\u0E7F]")
    return bool(re.search(pat, text))


def has_cjk_leakage(assistant_text: str | None, user_prompt: str | None, rules: dict[str, Any]) -> bool:
    if not assistant_text:
        return False
    cjk_cfg = rules.get("language_policy", {}).get("cjk_leakage", {})
    if not cjk_cfg.get("enabled", True):
        return False
    cjk_re = cjk_cfg.get("cjk_regex", r"[\u4E00-\u9FFF]")
    # Check Unified Ideographs + Extension A
    full_cjk_re = f"(?:{cjk_re}|[\\u3400-\\u4DBF])"
    if re.search(full_cjk_re, assistant_text):
        if cjk_cfg.get("reject_in_non_chinese_prompts", True) and user_prompt and re.search(full_cjk_re, user_prompt):
            return False
        return True
    # Also catch Vietnamese Latin-extended diacritics leaking inside Thai prose (#98)
    if has_thai_text(assistant_text, rules) and VIET_DIACRITIC_RE.search(assistant_text):
        if cjk_cfg.get("reject_in_non_chinese_prompts", True) and user_prompt and VIET_DIACRITIC_RE.search(user_prompt):
            return False
        return True
    return False


def should_drop_thai_prose(
    source: str,
    assistant_prose: str | None,
    rules: dict[str, Any],
    model: str | None = None,
) -> bool:
    if not assistant_prose or not has_thai_text(assistant_prose, rules):
        return False
    lp = rules.get("language_policy", {})
    if model:
        allowed_models = lp.get("thai_prose_allowed_models", [])
        low = model.lower()
        if any(fnmatch.fnmatch(low, pat.lower()) for pat in allowed_models):
            return False
    allowed = set(lp.get("thai_prose_allowed_sources", ["antigravity"]))
    dropped = set(lp.get("drop_thai_prose_from_sources", ["claude", "codex", "opencode"]))
    if source in dropped or source not in allowed:
        return True
    return False


def truncate_tool_result(text: str, rules: dict[str, Any]) -> tuple[str, bool]:
    """Truncate oversized tool_result keeping head, extracted error lines, and tail within cap."""
    trunc = rules.get("truncation", {})
    max_chars = int(trunc.get("max_tool_result_chars", 20000))
    if len(text) <= max_chars:
        return text, False

    head_chars = int(trunc.get("head_chars", 8000))
    tail_chars = int(trunc.get("tail_chars", 8000))
    preserve_errors = bool(trunc.get("preserve_error_lines", True))

    head = text[:head_chars]
    tail = text[-tail_chars:]
    middle = text[head_chars : len(text) - tail_chars]

    error_snippet = ""
    if preserve_errors and middle:
        err_lines = [ln.strip() for ln in middle.splitlines() if ERROR_LINE_RE.search(ln)]
        if err_lines:
            # Deduplicate while preserving order
            seen: set[str] = set()
            uniq: list[str] = []
            for ln in err_lines:
                if ln not in seen:
                    seen.add(ln)
                    uniq.append(ln)
            joined = "\n".join(uniq)
            budget = max(0, max_chars - head_chars - tail_chars - 120)
            if budget > 0:
                error_snippet = "\n...[TRUNCATED ERROR LINES]...\n" + joined[:budget] + "\n"

    marker = error_snippet if error_snippet else "\n...[TRUNCATED]...\n"
    combined = head + marker + tail
    if len(combined) > max_chars:
        # Trim head/tail symmetrically to guarantee strict <= max_chars
        overflow = len(combined) - max_chars
        cut_head = overflow // 2
        cut_tail = overflow - cut_head
        combined = head[: max(0, len(head) - cut_head)] + marker + tail[cut_tail:]
    return combined[:max_chars], True


def _iter_jsonl_lines(fp: Path) -> Iterator[str]:
    if fp.suffix == ".zst":
        dctx = zstd.ZstdDecompressor()
        with open(fp, "rb") as raw_fh:
            with dctx.stream_reader(raw_fh) as reader:
                text_stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
                for line in text_stream:
                    yield line
    else:
        with open(fp, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                yield line


def _serialize_args(args: Any) -> str:
    if isinstance(args, str):
        return args
    try:
        return json.dumps(args, sort_keys=True, ensure_ascii=False)
    except TypeError:
        return str(args)


def is_excluded_project_file(fp: Path, rules: dict[str, Any]) -> bool:
    """Whether a raw log path belongs to an excluded meta or system project folder (#98)."""
    patterns = rules.get("safety", {}).get("excluded_project_patterns") or []
    if not patterns:
        return False
    parts = [p.lower() for p in fp.parts]
    pats = [str(pat).lower() for pat in patterns]
    return any(fnmatch.fnmatch(part, pat) for part in parts for pat in pats)


def _extract_base64_image(
    block: Any,
    images_dir: Path,
    max_edge: int,
    cache: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Decode a base64 image block, downscale to <= max_edge, write once by sha256, and return metadata (#98)."""
    from PIL import Image

    b64_data: str | None = None
    if isinstance(block, dict):
        src = block.get("source")
        if isinstance(src, dict) and src.get("type") == "base64" and isinstance(src.get("data"), str):
            b64_data = src["data"]
    elif isinstance(block, str) and "data:image/" in block and ";base64," in block:
        b64_data = block.split(";base64,", 1)[1]
    if not b64_data:
        return None
    raw = base64.b64decode(b64_data)
    digest = hashlib.sha256(raw).hexdigest()[:24]
    if digest in cache:
        return dict(cache[digest])

    images_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{digest}.jpg"
    dest = images_dir / fname
    if dest.exists():  # written by an earlier run, perhaps with another `max_edge`: the file says what its size is
        with Image.open(dest) as old:
            w, h = old.size
    else:
        with Image.open(io.BytesIO(raw)) as im:
            w, h = im.size
            if max_edge > 0 and max(w, h) > max_edge:
                scale = max_edge / float(max(w, h))
                w = max(1, int(round(w * scale)))
                h = max(1, int(round(h * scale)))
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                im = im.resize((w, h), resample)
            if "A" in im.getbands():  # JPEG has no transparency: over white
                rgba = im.convert("RGBA")
                im = Image.new("RGB", im.size, (255, 255, 255))
                im.paste(rgba, mask=rgba.split()[3])
            else:
                im = im.convert("RGB")
            im.save(dest, format="JPEG", quality=88, optimize=True)
    meta = {"path": fname, "width": w, "height": h}
    cache[digest] = meta
    return dict(meta)


def _is_base64_image_block(block: Any) -> bool:
    if isinstance(block, dict):
        if block.get("type") == "image":
            return True
        src = block.get("source")
        if isinstance(src, dict) and src.get("type") == "base64":
            return True
    if isinstance(block, str) and "data:image/" in block and ";base64," in block:
        return True
    return False


def _filter_redundant_tool_calls(
    tool_calls: list[dict[str, Any]],
    prev_sig: tuple[str, str] | None,
    stats: dict[str, Any],
) -> tuple[list[dict[str, Any]], tuple[str, str] | None]:
    kept: list[dict[str, Any]] = []
    last = prev_sig
    for tc in tool_calls:
        fn = tc.get("function") or {}
        sig = (str(fn.get("name") or ""), str(fn.get("arguments") or ""))
        if last is not None and sig == last:
            stats["dropped_redundant_tool_calls"] += 1
            continue
        kept.append(tc)
        last = sig
    return kept, last


def _finalize_conversation(
    source: str,
    model: str | None,
    messages: list[dict[str, Any]],
    has_recovery: bool,
    rules: dict[str, Any],
    stats: dict[str, Any],
    source_session_uuid: str | None = None,
) -> list[dict[str, Any]]:
    # Strip any trailing assistant turn whose tool_calls never received a tool response
    while messages:
        last = messages[-1]
        if last.get("role") == "assistant" and last.get("tool_calls"):
            messages.pop()
            continue
        break

    # Ensure every emitted tool_call has a matching tool response (remove unmatched calls)
    responded_ids = {m.get("tool_call_id") for m in messages if m.get("role") == "tool" and m.get("tool_call_id")}
    cleaned_messages: list[dict[str, Any]] = []
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            matched = [tc for tc in m["tool_calls"] if tc.get("id") in responded_ids]
            m = dict(m)
            if matched:
                m["tool_calls"] = matched
            else:
                m.pop("tool_calls", None)
                if not (m.get("content") or "").strip() and not (m.get("reasoning_content") or "").strip():
                    continue
        if m.get("model") == model:  # said once, in the metadata
            m = {k: v for k, v in m.items() if k != "model"}
        cleaned_messages.append(m)
    messages = cleaned_messages

    user_msgs = [m for m in messages if m["role"] == "user"]
    asst_msgs = [m for m in messages if m["role"] == "assistant"]
    if not user_msgs or not asst_msgs or not model:
        return []

    parallel_count = sum(1 for m in asst_msgs if len(m.get("tool_calls") or []) >= 2)
    has_thai = any(has_thai_text(m.get("content") or "", rules) for m in asst_msgs)

    # Determine dominant/max thinking tier across assistant turns
    tiers = [classify_thinking_tier(m.get("reasoning_content") or "") for m in asst_msgs]
    if "deep" in tiers:
        tier = "deep"
    elif "routine" in tiers:
        tier = "routine"
    else:
        tier = "trivial"

    stats["records_emitted"][source] += 1
    stats["thinking_tiers"][tier] += 1

    metadata: dict[str, Any] = {
        "source": source,
        "model": model,
        "model_weight": get_model_weight(source, model, rules),
        "has_recovery": has_recovery,
        "parallel_tool_calls": parallel_count,
        "has_thai_prose": has_thai,
        "thinking_tier": tier,
        "training_use": "full",
    }
    if source_session_uuid:
        metadata["source_session_uuid"] = source_session_uuid
    return [
        {
            "messages": messages,
            "metadata": metadata,
        }
    ]


def _build_language_only_record(
    source: str,
    model: str,
    user_prompt: str,
    prose: str,
    tools_used_earlier: bool,
    rules: dict[str, Any],
    stats: dict[str, Any],
) -> dict[str, Any] | None:
    """One prompt/answer pair for language training: never carries tool calls or thinking."""
    request = USER_REQUEST_RE.search(user_prompt)
    prompt = (request.group(1) if request else user_prompt).strip()
    min_chars = int(rules.get("language_policy", {}).get("language_only_min_chars", 0))
    if not prompt or len(prose.strip()) < max(min_chars, 1):
        return None
    if has_cjk_leakage(prose, prompt, rules):
        stats["dropped_cjk_leakage"] += 1
        return None
    clean_prose, hits = redact_text(prose)
    stats["redaction_hits"] += hits
    stats["language_only_records"][source] += 1
    return {
        "messages": [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": clean_prose, "reasoning_content": ""},
        ],
        "metadata": {
            "source": source,
            "model": model,
            "model_weight": get_model_weight(source, model, rules),
            "has_recovery": False,
            "parallel_tool_calls": 0,
            "has_thai_prose": has_thai_text(clean_prose, rules),
            "thinking_tier": None,
            "training_use": "language_only",
            # The answer may refer to tool output from an earlier exchange that is not in this record
            "tools_used_earlier": tools_used_earlier,
        },
    }


def _build_tool_call_entry(call_id: str, name: str, args: Any, stats: dict[str, Any]) -> dict[str, Any]:
    cleaned_args, hits = _redact_arguments(args)
    stats["redaction_hits"] += hits
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": _serialize_args(cleaned_args),
        },
    }


def _emit_assistant_turn(
    source: str,
    model: str,
    thinking: str,
    prose: str,
    tool_calls: list[dict[str, Any]],
    last_user_prompt: str,
    prev_call_sig: tuple[str, str] | None,
    rules: dict[str, Any],
    stats: dict[str, Any],
) -> tuple[dict[str, Any] | None, tuple[str, str] | None]:
    # 1. CJK leakage: never taught, but later turns build on its calls and results, so it stays as context (#74)
    leaks_cjk = has_cjk_leakage(f"{thinking}\n{prose}".strip(), last_user_prompt, rules)

    # 2. Thai Prose Source Policy (with model-level allowlist for Fable 5.2 & Opus 5.6)
    if should_drop_thai_prose(source, prose, rules, model=model):
        stats["dropped_thai_prose"][source] += 1
        if not tool_calls:
            return None, prev_call_sig
        prose = ""

    # 3. Progressive reasoning loop filter (no flat length cap)
    if thinking.strip() and analyze_thinking_quality(thinking, rules)["is_redundant_loop"]:
        stats["dropped_redundant_loops"] += 1
        return None, prev_call_sig

    # 4. Redundant consecutive tool calls
    filtered_calls, new_sig = _filter_redundant_tool_calls(tool_calls, prev_call_sig, stats)

    # 5. Redact secrets & personal paths
    clean_thinking, h1 = redact_text(thinking)
    clean_prose, h2 = redact_text(prose)
    stats["redaction_hits"] += h1 + h2

    if not clean_thinking.strip() and not clean_prose.strip() and not filtered_calls:
        return None, new_sig

    msg: dict[str, Any] = {
        "role": "assistant",
        "content": clean_prose,
        "reasoning_content": clean_thinking,
        "model": model,
    }
    if leaks_cjk:
        stats["untaught_cjk_leakage"] += 1
        msg["context_only"] = True
    if filtered_calls:
        msg["tool_calls"] = filtered_calls

    stats["turns_kept"][source] += 1
    return msg, new_sig


_SESSION_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _claude_source_session_uuid(fp: Path) -> str | None:
    """Parent session UUID for a Claude transcript, including subagent files under `<uuid>/subagents/`."""
    if fp.parent.name == "subagents" and len(fp.parents) >= 2:
        candidate = fp.parents[1].name
    else:
        candidate = fp.stem
    return candidate if _SESSION_UUID_RE.fullmatch(candidate) else None


def normalize_claude_file(
    fp: Path,
    rules: dict[str, Any],
    stats: dict[str, Any],
    images_dir: Path | None = None,
    max_image_edge: int = 1024,
    image_cache: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Normalize a Claude Code JSONL file with streaming message.id deduplication."""
    if is_excluded_project_file(fp, rules):
        stats["skipped_excluded_files"] += 1
        return []
    stats["files_scanned"]["claude"] += 1
    img_cache = image_cache if image_cache is not None else {}

    image_tools = set(rules.get("safety", {}).get("image_tools") or [])
    tool_names: dict[str, str] = {}  # tool call id -> tool

    def picture(block: Any, call_id: str) -> dict[str, Any] | None:
        """The picture that a tool of `safety.image_tools` returned, as a file of `images_dir`; None for any other.

        Redaction reads text and cannot see what a picture shows. A picture file that the session read is what the
        agent rendered; a screenshot of the user's browser or desktop shows their accounts (#98).
        """
        if images_dir is None or tool_names.get(call_id) not in image_tools:
            return None
        try:
            meta = _extract_base64_image(block, images_dir, max_image_edge, img_cache)
        except Exception:
            return None
        if meta is not None:
            stats["extracted_images"] += 1
        return meta
    drop_types = set(rules.get("truncation", {}).get("drop_record_types") or [])

    # First pass: group streaming assistant records by message.id in encounter order
    events: list[tuple[str, Any]] = []
    asst_by_id: dict[str, dict[str, Any]] = {}
    asst_index_by_id: dict[str, int] = {}

    for line in _iter_jsonl_lines(fp):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            stats["parse_errors"] += 1
            continue

        rtype = str(rec.get("type") or "")
        if rtype in drop_types:
            stats["dropped_noise_records"] += 1
            continue

        if rtype == "assistant":
            msg = rec.get("message")
            if not isinstance(msg, dict):
                continue
            mid = msg.get("id")
            if mid:
                mid_s = str(mid)
                if mid_s in asst_by_id:
                    stats["claude_deduped_chunks"] += 1
                    # Claude Code writes one block per record, so append unseen blocks instead of replacing
                    existing = asst_by_id[mid_s]
                    if msg.get("model") and not existing.get("model"):
                        existing["model"] = msg["model"]
                    new_blocks = msg.get("content")
                    if isinstance(new_blocks, list):
                        existing["content"].extend(b for b in new_blocks if b not in existing["content"])
                    continue
                copied = {
                    "id": mid_s,
                    "model": msg.get("model") or rec.get("model"),
                    "content": list(msg.get("content") or []) if isinstance(msg.get("content"), list) else [],
                }
                asst_by_id[mid_s] = copied
                asst_index_by_id[mid_s] = len(events)
                events.append(("assistant", copied))
            else:
                events.append(("assistant", msg))
        elif rtype == "user":
            msg = rec.get("message")
            if isinstance(msg, dict):
                events.append(("user", msg))

    messages: list[dict[str, Any]] = []
    last_user_prompt = ""
    primary_model: str | None = None
    saw_error = False
    has_recovery = False
    prev_call_sig: tuple[str, str] | None = None
    pending_tool_call_ids: set[str] = set()

    for etype, payload in events:
        if etype == "user":
            content = payload.get("content")
            if isinstance(content, str):
                cleaned, hits = redact_text(content)
                stats["redaction_hits"] += hits
                if cleaned.strip():
                    last_user_prompt = cleaned
                    messages.append({"role": "user", "content": cleaned})
            elif isinstance(content, list):
                user_texts: list[str] = []
                for block in content:
                    if _is_base64_image_block(block):  # what the user pasted shows their screen: never extracted
                        stats["dropped_base64_blocks"] += 1
                        continue
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "tool_result":
                        tid = str(block.get("tool_use_id") or "")
                        if tid not in pending_tool_call_ids:
                            # Drop orphan tool_result whose parent assistant turn was filtered out
                            continue
                        pending_tool_call_ids.discard(tid)
                        if block.get("is_error") is True:
                            saw_error = True
                        raw_res = block.get("content")
                        tool_images: list[dict[str, Any]] = []
                        if isinstance(raw_res, list):
                            parts = []
                            for sub in raw_res:
                                if _is_base64_image_block(sub):
                                    meta = picture(sub, tid)
                                    if meta is not None:
                                        tool_images.append(meta)
                                    else:
                                        stats["dropped_base64_blocks"] += 1
                                    continue
                                if isinstance(sub, dict):
                                    parts.append(str(sub.get("text") or sub.get("content") or ""))
                                else:
                                    parts.append(str(sub))
                            res_str = "\n".join(parts)
                        else:
                            res_str = "" if raw_res is None else str(raw_res)
                        res_str, hits = redact_text(res_str)
                        stats["redaction_hits"] += hits
                        res_str, was_trunc = truncate_tool_result(res_str, rules)
                        if was_trunc:
                            stats["truncated_tool_results"] += 1
                        tool_msg: dict[str, Any] = {
                            "role": "tool",
                            "tool_call_id": tid,
                            "content": res_str,
                        }
                        if tool_images:
                            tool_msg["images"] = tool_images
                        messages.append(tool_msg)
                    elif btype == "text":
                        txt = str(block.get("text") or "")
                        if txt.strip():
                            user_texts.append(txt)
                if user_texts:
                    joined, hits = redact_text("\n".join(user_texts))
                    stats["redaction_hits"] += hits
                    last_user_prompt = joined
                    messages.append({"role": "user", "content": joined})

        elif etype == "assistant":
            model = payload.get("model")
            if not is_model_allowed("claude", model, rules):
                stats["turns_excluded_model"]["claude"] += 1
                continue

            thinking_parts: list[str] = []
            text_parts: list[str] = []
            tool_calls: list[dict[str, Any]] = []
            blocks = payload.get("content")
            if isinstance(blocks, list):
                for idx, block in enumerate(blocks):
                    if _is_base64_image_block(block):
                        stats["dropped_base64_blocks"] += 1
                        continue
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "thinking":
                        t = block.get("thinking") or ""
                        if isinstance(t, str) and t.strip():
                            thinking_parts.append(t)
                    elif btype == "text":
                        t = block.get("text") or ""
                        if isinstance(t, str) and t.strip():
                            text_parts.append(t)
                    elif btype == "tool_use":
                        cid = str(block.get("id") or f"call_{idx}")
                        tool_calls.append(
                            _build_tool_call_entry(cid, str(block.get("name") or ""), block.get("input", {}), stats)
                        )

            msg_out, prev_call_sig = _emit_assistant_turn(
                source="claude",
                model=str(model),
                thinking="\n".join(thinking_parts),
                prose="\n".join(text_parts),
                tool_calls=tool_calls,
                last_user_prompt=last_user_prompt,
                prev_call_sig=prev_call_sig,
                rules=rules,
                stats=stats,
            )
            if msg_out is not None:
                if primary_model is None:
                    primary_model = str(model)
                if saw_error:
                    has_recovery = True
                for tc in msg_out.get("tool_calls") or []:
                    pending_tool_call_ids.add(str(tc["id"]))
                    tool_names[str(tc["id"])] = tc["function"]["name"]
                messages.append(msg_out)

    return _finalize_conversation(
        "claude", primary_model, messages, has_recovery, rules, stats,
        source_session_uuid=_claude_source_session_uuid(fp),
    )


def normalize_antigravity_file(fp: Path, rules: dict[str, Any], stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize an Antigravity transcript JSONL file."""
    stats["files_scanned"]["antigravity"] += 1
    messages: list[dict[str, Any]] = []
    language_records: list[dict[str, Any]] = []
    selected_model: str | None = None
    tools_used_since_prompt = False
    tools_used_in_session = False
    last_user_prompt = ""
    first_sys_msg: str | None = None
    primary_model: str | None = None
    saw_error = False
    has_recovery = False
    prev_call_sig: tuple[str, str] | None = None
    call_counter = 0
    pending_tool_call_ids: list[str] = []

    for line in _iter_jsonl_lines(fp):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            stats["parse_errors"] += 1
            continue

        rtype = str(rec.get("type") or "")
        if rtype == "SYSTEM_MESSAGE":
            if first_sys_msg is None and not messages:
                raw_sys = str(rec.get("content") or rec.get("text") or "")
                cleaned_sys, hits = redact_text(raw_sys)
                stats["redaction_hits"] += hits
                if cleaned_sys.strip():
                    first_sys_msg = cleaned_sys
                    if not last_user_prompt:
                        last_user_prompt = cleaned_sys
        elif rtype in ("USER_INPUT", "USER_EXPLICIT"):
            raw_u = rec.get("content") or rec.get("text") or ""
            selections = MODEL_SELECTION_RE.findall(str(raw_u))
            if selections:
                selected_model = re.sub(r"[^a-z0-9.]+", "-", selections[-1].lower()).strip("-")
            tools_used_since_prompt = False
            cleaned, hits = redact_text(str(raw_u))
            stats["redaction_hits"] += hits
            if cleaned.strip():
                last_user_prompt = cleaned
                messages.append({"role": "user", "content": cleaned})

        elif rtype == "PLANNER_RESPONSE":
            model = rec.get("model") or selected_model
            tools_used_since_prompt = tools_used_since_prompt or bool(rec.get("tool_calls"))
            tools_used_in_session = tools_used_in_session or tools_used_since_prompt
            if not is_model_allowed("antigravity", model, rules):
                if is_language_only_model("antigravity", model, rules) and not tools_used_since_prompt:
                    answer = str(rec.get("response") or rec.get("text") or rec.get("content") or "")
                    record = _build_language_only_record(
                        "antigravity", str(model), last_user_prompt, answer, tools_used_in_session, rules, stats
                    )
                    if record is not None:
                        language_records.append(record)
                        continue
                stats["turns_excluded_model"]["antigravity"] += 1
                pending_tool_call_ids.clear()
                continue

            thinking = str(rec.get("thinking") or "")
            prose = str(rec.get("response") or rec.get("text") or rec.get("content") or "")
            tool_calls: list[dict[str, Any]] = []
            for tc in rec.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                call_counter += 1
                cid = str(tc.get("id") or f"ag_call_{call_counter}")
                args = tc.get("arguments", tc.get("args", {}))
                tool_calls.append(_build_tool_call_entry(cid, str(tc.get("name") or ""), args, stats))

            msg_out, prev_call_sig = _emit_assistant_turn(
                source="antigravity",
                model=str(model),
                thinking=thinking,
                prose=prose,
                tool_calls=tool_calls,
                last_user_prompt=last_user_prompt,
                prev_call_sig=prev_call_sig,
                rules=rules,
                stats=stats,
            )
            if msg_out is not None:
                if primary_model is None:
                    primary_model = str(model)
                if saw_error:
                    has_recovery = True
                for tc in msg_out.get("tool_calls") or []:
                    pending_tool_call_ids.append(str(tc["id"]))
                messages.append(msg_out)
            else:
                pending_tool_call_ids.clear()

        elif rtype not in ANTIGRAVITY_META_TYPES:
            # Tool result step (GENERIC, VIEW_FILE, RUN_COMMAND, CODE_ACTION, ERROR_MESSAGE, etc.)
            if not pending_tool_call_ids:
                continue
            status = str(rec.get("status") or "").upper()
            if status in ("ERROR", "FAILED") or rec.get("is_error") is True or rtype == "ERROR_MESSAGE":
                saw_error = True
            output = rec.get("output") or rec.get("result") or rec.get("content") or rec.get("error")
            if output is None:
                output = ""
            if _is_base64_image_block(output):
                stats["dropped_base64_blocks"] += 1
                output = "[IMAGE_DROPPED]"
            out_str, hits = redact_text(str(output))
            stats["redaction_hits"] += hits
            out_str, was_trunc = truncate_tool_result(out_str, rules)
            if was_trunc:
                stats["truncated_tool_results"] += 1
            paired_id = pending_tool_call_ids.pop(0)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": paired_id,
                    "content": out_str,
                }
            )

    if (
        first_sys_msg is not None
        and not any(m["role"] == "user" for m in messages)
        and any(m.get("tool_calls") for m in messages)
    ):
        messages.insert(0, {"role": "user", "content": first_sys_msg})

    return (
        _finalize_conversation("antigravity", primary_model, messages, has_recovery, rules, stats) + language_records
    )


def _extract_codex_reasoning(payload: dict[str, Any]) -> str:
    parts: list[str] = []
    summary = payload.get("summary")
    if isinstance(summary, list):
        for item in summary:
            if isinstance(item, str) and item.strip():
                parts.append(item)
            elif isinstance(item, dict):
                txt = item.get("text") or item.get("summary_text") or ""
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt)
    elif isinstance(summary, str) and summary.strip():
        parts.append(summary)
    txt = payload.get("text")
    if isinstance(txt, str) and txt.strip():
        parts.append(txt)
    return "\n".join(parts).strip()


def normalize_codex_file(fp: Path, rules: dict[str, Any], stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize a Codex rollout file (.jsonl or .jsonl.zst)."""
    stats["files_scanned"]["codex"] += 1
    messages: list[dict[str, Any]] = []
    last_user_prompt = ""
    current_model: str | None = None
    current_allowed = False
    primary_model: str | None = None
    saw_error = False
    has_recovery = False
    prev_call_sig: tuple[str, str] | None = None

    pending_thinking: list[str] = []
    pending_calls: list[dict[str, Any]] = []
    pending_tool_call_ids: set[str] = set()

    def _flush_assistant(prose: str = "") -> None:
        nonlocal primary_model, has_recovery, prev_call_sig
        if not current_allowed or not current_model:
            pending_thinking.clear()
            pending_calls.clear()
            return
        if not pending_thinking and not pending_calls and not prose.strip():
            return
        msg_out, prev_call_sig = _emit_assistant_turn(
            source="codex",
            model=current_model,
            thinking="\n".join(pending_thinking),
            prose=prose,
            tool_calls=list(pending_calls),
            last_user_prompt=last_user_prompt,
            prev_call_sig=prev_call_sig,
            rules=rules,
            stats=stats,
        )
        pending_thinking.clear()
        pending_calls.clear()
        if msg_out is not None:
            if primary_model is None:
                primary_model = current_model
            if saw_error:
                has_recovery = True
            for tc in msg_out.get("tool_calls") or []:
                pending_tool_call_ids.add(str(tc["id"]))
            messages.append(msg_out)

    try:
        for line in _iter_jsonl_lines(fp):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                stats["parse_errors"] += 1
                continue

            rtype = str(rec.get("type") or "")
            payload = rec.get("payload")
            if not isinstance(payload, dict):
                continue

            if rtype == "turn_context":
                _flush_assistant()
                model = payload.get("model")
                if model is not None:
                    current_model = str(model)
                current_allowed = is_model_allowed("codex", current_model, rules)
                if not current_allowed:
                    stats["turns_excluded_model"]["codex"] += 1

            elif rtype == "response_item":
                ptype = str(payload.get("type") or "")
                if ptype == "message":
                    role = str(payload.get("role") or "")
                    content_blocks = payload.get("content")
                    texts: list[str] = []
                    if isinstance(content_blocks, list):
                        for b in content_blocks:
                            if isinstance(b, dict):
                                txt = b.get("text") or b.get("output_text") or b.get("input_text") or ""
                                if isinstance(txt, str) and txt.strip():
                                    texts.append(txt)
                    elif isinstance(content_blocks, str):
                        texts.append(content_blocks)
                    joined = "\n".join(texts).strip()
                    if role == "user" and joined:
                        _flush_assistant()
                        cleaned, hits = redact_text(joined)
                        stats["redaction_hits"] += hits
                        last_user_prompt = cleaned
                        messages.append({"role": "user", "content": cleaned})
                    elif role == "assistant":
                        _flush_assistant(prose=joined)

                elif ptype == "reasoning" and current_allowed:
                    rtxt = _extract_codex_reasoning(payload)
                    if rtxt:
                        pending_thinking.append(rtxt)

                elif ptype in ("custom_tool_call", "function_call") and current_allowed:
                    cid = str(payload.get("call_id") or payload.get("id") or f"cx_{len(pending_calls) + 1}")
                    name = str(payload.get("name") or "")
                    raw_in = payload.get("input", payload.get("arguments", ""))
                    pending_calls.append(_build_tool_call_entry(cid, name, raw_in, stats))

                elif ptype in ("custom_tool_call_output", "function_call_output") and current_allowed:
                    _flush_assistant()
                    cid = str(payload.get("call_id") or "")
                    if cid not in pending_tool_call_ids:
                        continue
                    pending_tool_call_ids.discard(cid)
                    out = str(payload.get("output") or "")
                    if "Exit code: 1" in out or '"exit_code": 1' in out or payload.get("is_error") is True:
                        saw_error = True
                    out, hits = redact_text(out)
                    stats["redaction_hits"] += hits
                    out, was_trunc = truncate_tool_result(out, rules)
                    if was_trunc:
                        stats["truncated_tool_results"] += 1
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": cid,
                            "content": out,
                        }
                    )
        _flush_assistant()
    except zstd.ZstdError:
        stats["parse_errors"] += 1

    return _finalize_conversation("codex", primary_model, messages, has_recovery, rules, stats)


def normalize_opencode_db(
    db_path: Path,
    rules: dict[str, Any],
    stats: dict[str, Any],
    limit_sessions: int | None = None,
) -> list[dict[str, Any]]:
    """Read-only normalization of OpenCode SQLite legacy message/part tables."""
    db_path = Path(db_path)
    if not db_path.exists():
        return []
    stats["files_scanned"]["opencode"] += 1

    uri = f"file:{db_path.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    results: list[dict[str, Any]] = []
    try:
        cur = con.cursor()
        # Group messages by session_id, preserving insertion order via rowid
        sessions_msgs: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        allowed_sessions: set[str] = set()

        for msg_id, session_id, raw_data in cur.execute(
            "SELECT id, session_id, data FROM message ORDER BY rowid"
        ):
            if not raw_data:
                continue
            try:
                obj = json.loads(raw_data)
            except json.JSONDecodeError:
                stats["parse_errors"] += 1
                continue
            sid = str(session_id or "")
            role = obj.get("role")
            if role == "assistant":
                model = obj.get("modelID") or obj.get("model")
                if is_model_allowed("opencode", model, rules):
                    allowed_sessions.add(sid)
                else:
                    stats["turns_excluded_model"]["opencode"] += 1
            sessions_msgs.setdefault(sid, []).append((str(msg_id), obj))

        target_sessions = sorted(allowed_sessions)
        if limit_sessions is not None:
            target_sessions = target_sessions[:limit_sessions]
        target_set = set(target_sessions)

        # Load parts only for target sessions (uses SQLite WHERE filter instead of full 1.7GB table scan/sort)
        parts_by_msg: dict[str, list[dict[str, Any]]] = {}
        if target_sessions:
            placeholders = ",".join("?" for _ in target_sessions)
            query = f"SELECT message_id, session_id, data FROM part WHERE session_id IN ({placeholders}) ORDER BY rowid"
            for msg_id, _session_id, raw_data in cur.execute(query, target_sessions):
                if not raw_data:
                    continue
                try:
                    obj = json.loads(raw_data)
                except json.JSONDecodeError:
                    stats["parse_errors"] += 1
                    continue
                parts_by_msg.setdefault(str(msg_id), []).append(obj)

        for sid in target_sessions:
            messages: list[dict[str, Any]] = []
            last_user_prompt = ""
            primary_model: str | None = None
            saw_error = False
            has_recovery = False
            prev_call_sig: tuple[str, str] | None = None

            for msg_id, mobj in sessions_msgs.get(sid, []):
                role = mobj.get("role")
                parts = parts_by_msg.get(msg_id, [])
                if role == "user":
                    utexts = [str(p.get("text") or "") for p in parts if p.get("type") == "text"]
                    joined = "\n".join(t for t in utexts if t.strip()).strip()
                    if joined:
                        cleaned, hits = redact_text(joined)
                        stats["redaction_hits"] += hits
                        last_user_prompt = cleaned
                        messages.append({"role": "user", "content": cleaned})
                elif role == "assistant":
                    model = mobj.get("modelID") or mobj.get("model")
                    if not is_model_allowed("opencode", model, rules):
                        continue
                    thinking_parts: list[str] = []
                    prose_parts: list[str] = []
                    tool_calls: list[dict[str, Any]] = []
                    tool_outputs: list[tuple[str, str, bool]] = []

                    for idx, p in enumerate(parts):
                        ptype = str(p.get("type") or "")
                        if ptype == "reasoning":
                            t = str(p.get("text") or "")
                            if t.strip():
                                thinking_parts.append(t)
                        elif ptype == "text":
                            t = str(p.get("text") or "")
                            if t.strip():
                                prose_parts.append(t)
                        elif ptype == "tool":
                            cid = str(p.get("callID") or p.get("id") or f"oc_{idx}")
                            name = str(p.get("tool") or p.get("name") or "")
                            state = p.get("state") if isinstance(p.get("state"), dict) else {}
                            tool_calls.append(
                                _build_tool_call_entry(cid, name, state.get("input", p.get("input", {})), stats)
                            )
                            is_err = str(state.get("status") or "").lower() == "error" or bool(state.get("error"))
                            out_txt = str(state.get("output") or state.get("error") or "")
                            tool_outputs.append((cid, out_txt, is_err))

                    msg_out, prev_call_sig = _emit_assistant_turn(
                        source="opencode",
                        model=str(model),
                        thinking="\n".join(thinking_parts),
                        prose="\n".join(prose_parts),
                        tool_calls=tool_calls,
                        last_user_prompt=last_user_prompt,
                        prev_call_sig=prev_call_sig,
                        rules=rules,
                        stats=stats,
                    )
                    if msg_out is not None:
                        if primary_model is None:
                            primary_model = str(model)
                        if saw_error:
                            has_recovery = True
                        messages.append(msg_out)
                        kept_ids = {str(tc["id"]) for tc in (msg_out.get("tool_calls") or [])}
                        for cid, out_txt, is_err in tool_outputs:
                            if cid not in kept_ids:
                                continue
                            if is_err:
                                saw_error = True
                            out_clean, hits = redact_text(out_txt)
                            stats["redaction_hits"] += hits
                            out_clean, was_trunc = truncate_tool_result(out_clean, rules)
                            if was_trunc:
                                stats["truncated_tool_results"] += 1
                            messages.append({"role": "tool", "tool_call_id": cid, "content": out_clean})

            results.extend(_finalize_conversation(
                "opencode", primary_model, messages, has_recovery, rules, stats, source_session_uuid=sid,
            ))
    finally:
        con.close()

    return results


def _collect_antigravity_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    by_parent: dict[Path, list[Path]] = {}
    for fp in root.rglob("transcript*.jsonl"):
        if fp.name in ("transcript_full.jsonl", "transcript.jsonl"):
            by_parent.setdefault(fp.parent, []).append(fp)
    selected: list[Path] = []
    for files in by_parent.values():
        full = next((f for f in files if f.name == "transcript_full.jsonl"), None)
        selected.append(full if full is not None else files[0])
    return sorted(selected, key=lambda p: p.stat().st_mtime, reverse=True)


def run_pipeline(
    config_path: Path,
    out_path: Path,
    manifest_path: Path,
    limit_per_source: int | None = None,
    images_dir: Path | None = None,
    max_image_edge: int | None = None,
) -> dict[str, Any]:
    rules_bytes = config_path.read_bytes()
    rules_sha256 = hashlib.sha256(rules_bytes).hexdigest()
    rules = yaml.safe_load(rules_bytes.decode("utf-8"))
    sources_cfg = rules.get("sources", {})
    stats = new_manifest_stats()
    edge = int(max_image_edge if max_image_edge is not None else rules.get("truncation", {}).get("max_image_edge", 1024))
    image_cache: dict[str, dict[str, Any]] = {}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    with open(out_path, "w", encoding="utf-8") as out_fh:
        def _write_records(recs: list[dict[str, Any]]) -> None:
            for r in recs:
                out_fh.write(json.dumps(r, ensure_ascii=False) + "\n")

        # 1. Antigravity
        ag_cfg = sources_cfg.get("antigravity", {})
        if ag_cfg.get("enabled", True):
            ag_roots = [ag_cfg["path"], *(ag_cfg.get("extra_paths") or [])]
            ag_files = [fp for root in ag_roots for fp in _collect_antigravity_files(Path(root).expanduser())]
            emitted = 0
            for fp in ag_files:
                if limit_per_source is not None and emitted >= limit_per_source:
                    break
                recs = normalize_antigravity_file(fp, rules, stats)
                if recs:
                    _write_records(recs)
                    emitted += len(recs)

        # 2. Claude
        cl_cfg = sources_cfg.get("claude", {})
        if cl_cfg.get("enabled", True):
            cl_root = Path(cl_cfg["path"]).expanduser()
            if cl_root.exists():
                cl_files = sorted(cl_root.rglob("*.jsonl"), key=lambda p: p.stat().st_size)
                emitted = 0
                for fp in cl_files:
                    if limit_per_source is not None and emitted >= limit_per_source:
                        break
                    recs = normalize_claude_file(
                        fp, rules, stats, images_dir=images_dir, max_image_edge=edge, image_cache=image_cache
                    )
                    if recs:
                        _write_records(recs)
                        emitted += len(recs)

        # 3. Codex
        cx_cfg = sources_cfg.get("codex", {})
        if cx_cfg.get("enabled", True):
            cx_root = Path(cx_cfg["path"]).expanduser()
            if cx_root.exists():
                cx_files = sorted(
                    list(cx_root.rglob("*.jsonl.zst")) + list(cx_root.rglob("*.jsonl")),
                    key=(lambda p: p.stat().st_size) if limit_per_source is not None else (lambda p: p.stat().st_mtime),
                    reverse=(limit_per_source is None),
                )
                emitted = 0
                for fp in cx_files:
                    if limit_per_source is not None and emitted >= limit_per_source:
                        break
                    recs = normalize_codex_file(fp, rules, stats)
                    if recs:
                        _write_records(recs)
                        emitted += len(recs)

        # 4. OpenCode
        oc_cfg = sources_cfg.get("opencode", {})
        if oc_cfg.get("enabled", True):
            oc_path = Path(oc_cfg["path"]).expanduser()
            recs = normalize_opencode_db(oc_path, rules, stats, limit_sessions=limit_per_source)
            _write_records(recs)

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "filter_rules_sha256": rules_sha256,
        "limit_per_source": limit_per_source,
        "files_scanned": dict(stats["files_scanned"]),
        "records_emitted": dict(stats["records_emitted"]),
        "language_only_records": dict(stats["language_only_records"]),
        "turns_kept": dict(stats["turns_kept"]),
        "turns_excluded_model": dict(stats["turns_excluded_model"]),
        "claude_deduped_chunks": stats["claude_deduped_chunks"],
        "dropped_noise_records": stats["dropped_noise_records"],
        "dropped_base64_blocks": stats["dropped_base64_blocks"],
        "extracted_images": stats["extracted_images"],
        "skipped_excluded_files": stats["skipped_excluded_files"],
        "dropped_thai_prose": dict(stats["dropped_thai_prose"]),
        "dropped_cjk_leakage": stats["dropped_cjk_leakage"],
        "untaught_cjk_leakage": stats["untaught_cjk_leakage"],
        "dropped_redundant_loops": stats["dropped_redundant_loops"],
        "dropped_redundant_tool_calls": stats["dropped_redundant_tool_calls"],
        "truncated_tool_results": stats["truncated_tool_results"],
        "redaction_hits": stats["redaction_hits"],
        "thinking_tiers": dict(stats["thinking_tiers"]),
        "parse_errors": stats["parse_errors"],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def sanitize_export(src: Path, out_path: Path) -> tuple[int, int]:
    """Apply this machine's redaction to a normalized export produced on another machine."""
    records = hits = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Replace the output only after the whole export was read, so a failure keeps the previous file
    tmp_path = out_path.with_name(out_path.name + ".tmp")
    with open(tmp_path, "w", encoding="utf-8", errors="replace") as out_fh:
        for line in _iter_jsonl_lines(src):
            if not line.strip():
                continue
            rec = json.loads(line)
            for msg in rec["messages"]:
                calls = msg.pop("tool_calls", None)
                for key, value in msg.items():
                    msg[key], n = _redact_obj(value)
                    hits += n
                if calls is None:
                    continue
                for call in calls:
                    fn = call["function"]
                    fn["arguments"], n = _redact_arguments(fn["arguments"])
                    hits += n
                msg["tool_calls"] = calls
            records += 1
            out_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    tmp_path.replace(out_path)
    return records, hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only redactor & Qwen4 normalizer for MinosFT.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--out", type=Path, default=None, help=f"Default: {DEFAULT_OUT_PATH.name} in data/interim")
    parser.add_argument(
        "--sanitize",
        type=Path,
        metavar="EXPORT",
        help="Only re-apply redaction to a normalized .jsonl/.jsonl.zst export; requires --out",
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument(
        "--limit-per-source",
        type=int,
        default=None,
        help="Cap emitted conversations per source (useful for bounded dry-runs)",
    )
    parser.add_argument(
        "--images-dir",
        type=Path,
        default=None,
        help="Extract deduplicated downscaled screenshots into this folder instead of dropping base64 images (#98)",
    )
    parser.add_argument(
        "--max-image-edge",
        type=int,
        default=None,
        help="Maximum long-edge pixel size for extracted images (defaults to truncation.max_image_edge, 1024)",
    )
    args = parser.parse_args(argv)

    if args.sanitize is not None:
        if args.out is None or args.out.resolve() == args.sanitize.resolve():
            parser.error("--sanitize needs an --out path different from the export")
        records, hits = sanitize_export(args.sanitize, args.out)
        print(f"Sanitized {records} records ({hits} redactions) to {args.out}")
        return 0

    args.out = args.out or DEFAULT_OUT_PATH
    manifest = run_pipeline(
        args.config,
        args.out,
        args.manifest,
        args.limit_per_source,
        images_dir=args.images_dir,
        max_image_edge=args.max_image_edge,
    )
    print(f"Wrote normalized JSONL to {args.out} and manifest to {args.manifest}")
    print(json.dumps(manifest["records_emitted"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
