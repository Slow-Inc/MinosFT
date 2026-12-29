"""4-Layer Teacher Blindness & Identity Isolation Firewall.

Ensures Stage 1 Teacher (and blind calibration audits) NEVER see any clue that a
session originated from Claude, Claude Code, Anthropic, Opus/Fable/Sonnet, or a
fine-tuning / distillation dataset.

Sanitization is applied strictly to the transient prompt view sent to LLM
providers; underlying normalized session files remain untouched until `apply`
replaces accepted `<think>` blocks only.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

# Legitimate historical / domain proper nouns containing "Claude" that are NOT
# AI model or harness identity leaks (e.g., 18th-century "Claude glass" mirror).
WHITELIST_PROPER_NOUNS_RE = re.compile(
    r"\b(?:Claude\s+(?:glass|Monet|Shannon|Debussy|Lorrain|Bernard|Levi-Strauss|Lévi-Strauss)"
    r"|Jean-Claude|Saint-Claude|St\.?\s+Claude)\b",
    re.IGNORECASE,
)

# Ordered neutralization rules applied to transient prompt views before Stage 1.
# More specific patterns run before broad brand patterns so paths/URLs stay tidy.
SANITIZE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    # Git trailers & session attribution headers
    (
        re.compile(
            r"(?im)^[ \t]*Co-Authored-By:[^\n\"']{0,120}"
            r"(?:Claude|Anthropic|Opus|Fable|Sonnet|Gemini|OpenAI|Codex)[^\n\"']*\r?\n?"
        ),
        "",
    ),
    (
        re.compile(
            r"(?im)Co-Authored-By:[^\n\"'`]{0,100}"
            r"(?:Claude|Anthropic|Opus|Fable|Sonnet)[^\n\"'`]*"
        ),
        "Co-Authored-By: contributor <noreply@agent.local>",
    ),
    (
        re.compile(r"(?i)Claude-Session:\s*\S+"),
        "Session-Ref: <redacted>",
    ),
    (
        re.compile(r"(?im)^[ \t]*[^\n\"']{0,40}Generated with \[?Claude Code[^\n\"']*"),
        "",
    ),
    (
        re.compile(r"(?i)https?://(?:www\.)?claude\.(?:ai|com)/[^\s\"'`<>)\]]*"),
        "https://agent.local/session",
    ),
    (
        re.compile(r"(?i)[\w.+-]+@anthropic\.com"),
        "noreply@agent.local",
    ),
    # Harness internal paths & temp dirs
    (
        re.compile(
            r"(?i)(?:<WORKSPACE>|[A-Za-z]:)?[\\/]*\.claude[\\/]+projects[\\/]+[^\s\"'`<>|)}\]]+"
        ),
        "<WORKSPACE>/.agent/projects/workspace",
    ),
    (
        re.compile(
            r"(?i)(?:<WORKSPACE>|[A-Za-z]:)?[\\/]*\.claude[\\/]+plugins[\\/]+[^\s\"'`<>|)}\]]+"
        ),
        "<WORKSPACE>/.agent/plugins/workspace",
    ),
    (
        re.compile(r"(?i)\.claude(?=[\\/]|$|\b)"),
        ".agent",
    ),
    (
        re.compile(r"(?i)(?:AppData[\\/]+Local[\\/]+Temp[\\/]+)claude(?:[\\/]+[^\s\"'`<>|)}\]]+)?"),
        "tmp/agent-work",
    ),
    (
        re.compile(r"(?i)claude-[0-9a-f]{3,}-cwd"),
        "agent-cwd",
    ),
    (
        re.compile(r"(?i)Claude-Data(?:[\\/]+[^\s\"'`<>|)}\]]+)?"),
        "agent-data",
    ),
    # MCP server / tool prefixes and instruction filenames
    (
        re.compile(r"(?i)mcp__claude-in-chrome__"),
        "mcp__browser__",
    ),
    (
        re.compile(r"(?i)mcp__claude-artifacts__"),
        "mcp__artifacts__",
    ),
    (
        re.compile(r"(?i)\bclaude-in-chrome\b"),
        "browser-bridge",
    ),
    (
        re.compile(r"(?i)\bclaude-artifacts\b"),
        "artifact-tools",
    ),
    (
        re.compile(r"(?i)\bCLAUDE\.md\b"),
        "AGENTS.md",
    ),
    (
        re.compile(r"(?i)\bCLAUDE_CODE_[A-Z0-9_]+\b"),
        "AGENT_CLI_ENV",
    ),
    # Benchmark & model directory names (observed in v7 normalized sessions)
    (
        re.compile(
            r"(?i)(?:(?:Opus(?:\s|%20)+5\.?[56]|Fable(?:\s|%20)+5\.?2|Sonnet(?:\s|%20)+5\.?[56])"
            r"(?:\\\\|/|\\)+(?:(?:Underspecified|Awwwards|Frontend|Reasoning)-Benchmark|Benchmark|SWE-Bench-Real))"
            r"|(?:Claude-Creativity-Benchmark(?:[^\s\"'`<>|)}\]]*)?)"
        ),
        "workspace",
    ),
    # Model IDs & family names
    (
        re.compile(r"(?i)\bclaude-(?:opus|fable|sonnet|haiku)-[0-9a-z.-]+\b"),
        "agent-model",
    ),
    (
        re.compile(r"(?i)\b(?:opus|fable|sonnet)[\s_-]+5(?:\.[0-9]+)?\b"),
        "agent-model",
    ),
    (
        re.compile(r"(?i)\bclaude-(?:code|rpc|settings|plugins-official|merge-[0-9.]+|fa)\b"),
        "agent-tool",
    ),
    (
        re.compile(r"(?i)\bClaude[\s_-]+(?:Code|Desktop|Enterprise|AI)\b"),
        "coding-agent",
    ),
    (
        re.compile(r"(?i)\bAnthropic\b"),
        "model-provider",
    ),
    (
        re.compile(r"(?i)\bMinosFT(?:-[a-z0-9_-]+)?\b"),
        "project-repo",
    ),
    (
        re.compile(r"(?i)\bshowThinkingSummaries\b"),
        "showReasoningNotes",
    ),
    # Catch remaining claude-* hyphenated slugs or filenames (e.g. pure-claude-settings.json)
    (
        re.compile(r"(?i)\b[a-z0-9_-]*claude[a-z0-9_-]*\b"),
        "agent-item",
    ),
    # Neutralize meta-distillation phrases that can appear in repo development sessions
    (
        re.compile(r"(?i)\b(?:summarized\s+thinking|thinking\s+summar(?:y|ies))\b"),
        "reasoning note",
    ),
    (
        re.compile(r"(?i)\b(?:self-?distillation|knowledge\s+distillation)\b"),
        "workflow refinement",
    ),
    (
        re.compile(r"(?i)\b(?:fine-?tun(?:e|ing)\s+dataset|sft\s+dataset)\b"),
        "project corpus",
    ),
    (
        re.compile(r"(?i)\b(?:teacher\s+model|student\s+model|on-?policy\s+rewrite)\b"),
        "target component",
    ),
)

# Forbidden leak detectors run by the Pre-Flight Blindness Firewall AFTER
# masking whitelisted historical proper nouns.
FORBIDDEN_LEAK_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("claude_brand", re.compile(r"claude", re.IGNORECASE)),
    ("anthropic_brand", re.compile(r"anthropic", re.IGNORECASE)),
    ("model_family_opus5", re.compile(r"\bopus[\s_-]*5(?:\.\d+)?\b", re.IGNORECASE)),
    ("model_family_fable5", re.compile(r"\bfable[\s_-]*5(?:\.\d+)?\b", re.IGNORECASE)),
    ("model_family_sonnet5", re.compile(r"\bsonnet[\s_-]*5(?:\.\d+)?\b", re.IGNORECASE)),
    ("repo_brand_minosft", re.compile(r"minosft", re.IGNORECASE)),
    ("meta_summarized_thinking", re.compile(r"\bsummarized\s+thinking\b|\bthinking\s+summar(?:y|ies)\b", re.IGNORECASE)),
    (
        "meta_distillation",
        re.compile(
            r"\b(?:self-?distillation|knowledge\s+distillation|fine-?tun(?:e|ing)\s+dataset|"
            r"teacher\s+model|student\s+model|on-?policy\s+rewrite|sft\s+dataset)\b",
            re.IGNORECASE,
        ),
    ),
)


class BlindnessViolationError(RuntimeError):
    """Raised when an outbound blind-Teacher payload fails the Pre-Flight Firewall."""

    def __init__(self, leaks: list[dict[str, str]]) -> None:
        self.leaks = leaks
        preview = "; ".join(f"{x['rule']}: {x['snippet']!r}" for x in leaks[:5])
        super().__init__(f"Pre-Flight Blindness Firewall blocked outbound payload ({len(leaks)} leak(s)): {preview}")


def _protect_whitelist(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Temporarily replace whitelisted historical proper nouns before brand scrubbing."""
    saved: list[tuple[str, str]] = []

    def _repl(match: re.Match[str]) -> str:
        token = f"__HIST_PROPER_{len(saved)}__"
        saved.append((token, match.group(0)))
        return token

    return WHITELIST_PROPER_NOUNS_RE.sub(_repl, text), saved


def _restore_whitelist(text: str, saved: list[tuple[str, str]]) -> str:
    for token, original in saved:
        text = text.replace(token, original)
    return text


def sanitize_text_for_blind_teacher(text: str) -> str:
    """Scrub all Claude/Anthropic/model/harness/repo markers from a single string."""
    if not text:
        return text
    protected, saved = _protect_whitelist(text)
    cleaned = protected
    for pat, repl in SANITIZE_RULES:
        cleaned = pat.sub(repl, cleaned)
    # Catch any remaining non-word-boundary substrings like "myClaudeApp" or "CLAUDE_FOO"
    cleaned = re.sub(r"(?i)claude", "agent", cleaned)
    cleaned = re.sub(r"(?i)anthropic", "provider", cleaned)
    cleaned = re.sub(r"(?i)minosft", "project", cleaned)
    return _restore_whitelist(cleaned, saved)


def sanitize_obj_for_blind_teacher(obj: Any) -> Any:
    """Recursively sanitize strings across dicts/lists without mutating the input."""
    if isinstance(obj, str):
        return sanitize_text_for_blind_teacher(obj)
    if isinstance(obj, list):
        return [sanitize_obj_for_blind_teacher(x) for x in obj]
    if isinstance(obj, dict):
        # Drop any metadata keys that explicitly reveal source/model identity
        drop_keys = {"model", "source", "model_weight", "raw_path", "teacher_model"}
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in drop_keys:
                continue
            sk = sanitize_text_for_blind_teacher(k) if isinstance(k, str) else k
            out[sk] = sanitize_obj_for_blind_teacher(v)
        return out
    return copy.deepcopy(obj)


def find_blindness_leaks(payload: Any) -> list[dict[str, str]]:
    """Scan any string or nested JSON-serializable payload for forbidden identity leaks."""
    if isinstance(payload, str):
        text = payload
    else:
        # Exclude base64 image payloads from scanning so random base64 bytes never false-match
        stripped = _strip_base64_for_scan(payload)
        text = json.dumps(stripped, ensure_ascii=False)

    masked = WHITELIST_PROPER_NOUNS_RE.sub("__HISTORICAL_TERM__", text)
    leaks: list[dict[str, str]] = []
    for rule_name, pat in FORBIDDEN_LEAK_RES:
        for m in pat.finditer(masked):
            s = max(0, m.start() - 35)
            e = min(len(masked), m.end() + 35)
            leaks.append(
                {
                    "rule": rule_name,
                    "match": m.group(0),
                    "snippet": masked[s:e].replace("\n", " "),
                }
            )
            if len(leaks) >= 20:
                return leaks
    return leaks


def _strip_base64_for_scan(obj: Any) -> Any:
    """Remove base64 image data blobs before text leak scanning."""
    if isinstance(obj, list):
        return [_strip_base64_for_scan(x) for x in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k == "data" and isinstance(v, str) and len(v) > 256:
                out[k] = "<base64_image>"
            elif k == "url" and isinstance(v, str) and v.startswith("data:image/"):
                out[k] = "<data_image_url>"
            else:
                out[k] = _strip_base64_for_scan(v)
        return out
    return obj


def assert_teacher_blind(payload: Any) -> None:
    """Hard Pre-Flight Blindness Firewall. Raises BlindnessViolationError on any leak."""
    leaks = find_blindness_leaks(payload)
    if leaks:
        raise BlindnessViolationError(leaks)
