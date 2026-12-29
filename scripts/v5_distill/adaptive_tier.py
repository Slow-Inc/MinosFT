"""Deterministic Adaptive Thinking Tier annotator (policy 2026-12-29).

Rules are intentionally deterministic and auditable: they use the task prompt,
window context, actions and source path/pack, never the model's thinking length
and never model/effort as a Tier feature. Manual audit remains required before
final training data is frozen; see docs/research/adaptive-thinking-tier-policy.md.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .extractor import (
    BENCHMARK_PACK_PATTERNS,
    FAILURE_HINT_RE,
    WRITE_TOOLS,
    benchmark_probe_text,
    is_benchmark_messages,
)

TASK_TIERS = ("T0", "T1", "T2", "T3")
TIER_ORDER = {tier: i for i, tier in enumerate(TASK_TIERS)}
TIER_PHASES = ("initial_plan", "execute", "recover")
TIER_TRANSITIONS = ("escalate", "de-escalate", "none")
TASK_FAMILIES = ("swe_deep_codebase", "taste_frontend_3d", "other_weak_area")
PRIMARY_QUOTA_GROUPS = ("swe_behavior", "taste_frontend_3d")

TASTE_BENCHMARK_PACKS = {
    "Frontend-Benchmark",
    "Awwwards-Benchmark",
    "Underspecified-Benchmark",
    "STRATA Architectural",
}
OTHER_WEAK_BENCHMARK_PACKS = {
    "Reasoning-Benchmark",
    "Claude Creativity-Benchmark",
}

SHELL_TOOLS = {"Bash", "bash", "PowerShell", "exec_command", "shell_command", "run_command"}
MUTATION_TOOL_NAMES = set(WRITE_TOOLS) | {"replace_file_content", "str_replace_editor"}
MUTATING_SHELL_RE = re.compile(
    r"(?:^|[;&|]\s*|\s)(?:sed\s+-i|perl\s+-pi|tee\b|mv\b|cp\b|rm\b|mkdir\b|touch\b|"
    r"Set-Content\b|Out-File\b|New-Item\b|Add-Content\b|"
    r"git\s+(?:add|commit|merge|rebase|checkout|switch|reset|apply|cherry-pick)\b|"
    r"npm\s+(?:install|ci)\b|pnpm\s+(?:install|add)\b|yarn\s+(?:add|install)\b|"
    r"pip\s+install\b|cat\s*>|cat\s*<<)"
    r"|(?:^|\s)>{1,2}\s*(?!/dev/null\b|/tmp/)",
    re.I,
)
VERIFY_COMMAND_RE = re.compile(
    r"\b(?:pytest|python\s+-m\s+pytest|unittest|npm\s+(?:run\s+)?test|pnpm\s+(?:run\s+)?test|"
    r"yarn\s+test|bun\s+test|node\s+--test|jest|vitest|mocha|cargo\s+test|go\s+test|ctest|"
    r"make\s+(?:test|check)|tsc\b|eslint\b|ruff\b|mypy\b|pyright\b|biome\b|shellcheck\b|"
    r"bash\s+-n\b|git\s+diff\b)",
    re.I,
)
TASTE_PATH_EXT_RE = re.compile(
    r"[\w./\\-]+\.(?:html?|css|scss|sass|less|tsx|jsx|vue|svelte)\b", re.I
)
PATH_TOKEN_RE = re.compile(
    r"[\w./\\-]+\.(?:py|ts|tsx|js|jsx|html?|css|scss|sass|less|vue|svelte|md|json|ya?ml|toml|sh|cu|cuh|go|rs|java|kt|cpp|c|h)\b",
    re.I,
)
T3_PROMPT_RE = re.compile(
    r"\b(?:architecture|architectural|system design|systems design|migration|migrate|"
    r"refactor|refactoring|redesign|rewrite|overhaul|multi[- ]file|multiple files|"
    r"full[- ]stack|end[- ]to[- ]end|production[- ]grade|monorepo|distributed|"
    r"microservices?|data pipeline|entire (?:codebase|project|repo)|"
    r"whole (?:codebase|project|repo)|from scratch|design and build)\b"
    r"|\b(?:build|create|implement)\s+(?:a|an|the)\s+(?:complete|full|multi[- ]file|production[- ]grade)?\s*"
    r"(?:web app|website|web site|landing page|dashboard|storefront|configurator|portal|3d|game)\b"
    r"|สถาปัตยกรรม|ออกแบบระบบ|ย้ายระบบ|รีแฟกเตอร์|ปรับโครงสร้าง|หลายไฟล์|ทั้งโปรเจกต์|ทั้งโปรเจ็กต์|"
    r"สร้างเว็บ|ทำเว็บ|ออกแบบและสร้าง|แลนดิ้ง|หน้าเว็บ|เว็บแอป|เว็บไซต์|แดชบอร์ด|จากศูนย์",
    re.I,
)
T2_PROMPT_RE = re.compile(
    r"\b(?:fix|bug|error|fail|failure|debug|patch|update|change|modify|add|implement|support|"
    r"handle|improve|optimize|investigate|diagnose|test|verify|check|write|create|build|make|"
    r"generate|convert|parse|refactor|migrate|run)\b"
    r"|แก้|ตรวจ|ทดสอบ|ปรับ|เพิ่ม|อัปเดต|บั๊ก|ข้อผิดพลาด|สร้าง|เขียน|แปลง|รัน",
    re.I,
)
TASTE_STRONG_RE = re.compile(
    r"\b(?:landing page|web app|webapp|website|web site|webpage|web page|frontend|front-end|"
    r"design system|typography|visual design|redesign|3d|three\.js|threejs|react-three-fiber|r3f|"
    r"webgl|shader|canvas|interactive|storefront|configurator|poster|hero section|ui/ux|ux/ui|aesthetic)\b"
    r"|html\s*/\s*(?:css\s*/\s*)?js|html/css|html\s*/\s*css"
    r"|เว็บแอป|เว็บไซต์|หน้าเว็บ|แลนดิ้ง|ออกแบบหน้าเว็บ|ออกแบบเว็บ|ออกแบบ ui|ออกแบบยูไอ|ดีไซน์หน้าเว็บ|"
    r"ธีมสี|เลย์เอาต์|แอนิเมชัน|3 มิติ|\b3d\b",
    re.I,
)
TASTE_MODERATE_RE = re.compile(
    r"\b(?:dashboard|ui|ux|react|component|design|page|app|web|html|css|scss|tailwind|"
    r"layout|responsive|mobile-first|interactive|animation|game|theme|jsx|tsx|vue|svelte)\b"
    r"|หน้า|แอป|ออกแบบ|ดีไซน์|ธีม|สี|ตัวอักษร",
    re.I,
)
SWE_CONTEXT_RE = re.compile(
    r"real repository|checked out at commit|git status|git diff|review a change as an outsider|"
    r"security review|workflow authoring reference|investigate and fix the issue",
    re.I,
)
TASTE_SCORE_THRESHOLD = 4  # strong=2, moderate=1, web-file +1, image +2; audited manually before freeze


def _probe_text(messages: list[dict[str, Any]]) -> str:
    """Same first-four-user-message probe as extractor.is_benchmark_messages."""
    return benchmark_probe_text(messages)


def _strip_wrappers(text: str) -> str:
    return re.sub(
        r"<local-command-caveat>.*?</local-command-caveat>", " ", text or "", flags=re.S | re.I
    ).strip()


def task_prompt_text(messages: list[dict[str, Any]]) -> str:
    """First substantive user prompt; wrappers stripped for deterministic prompt features."""
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "user":
            text = _strip_wrappers(str(m.get("content") or ""))
            if text:
                return text
    return ""


def detect_benchmark_pack(messages: list[dict[str, Any]]) -> str | None:
    """Return the benchmark pack for a task-path prompt, else None."""
    probe = _probe_text(messages)
    for name, pattern in BENCHMARK_PACK_PATTERNS:
        if pattern.search(probe):
            return name
    return None


def _tool_calls(msg: dict[str, Any]) -> list[dict[str, Any]]:
    return [tc for tc in (msg.get("tool_calls") or []) if isinstance(tc, dict)]


def _call_args(tc: dict[str, Any]) -> dict[str, Any]:
    args = (tc.get("function") or {}).get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except (TypeError, ValueError):
            return {}
    return args if isinstance(args, dict) else {}


def _tool_name(tc: dict[str, Any]) -> str:
    return str((tc.get("function") or {}).get("name") or "")


def _is_mutating_call(tc: dict[str, Any]) -> bool:
    name = _tool_name(tc)
    args = _call_args(tc)
    if name in MUTATION_TOOL_NAMES:
        return True
    if name in SHELL_TOOLS:
        command = str(args.get("command") or args.get("cmd") or args.get("script") or "")
        return bool(MUTATING_SHELL_RE.search(command))
    return False


def _file_path_from_call(tc: dict[str, Any]) -> str | None:
    args = _call_args(tc)
    for key in ("file_path", "path", "target_file", "notebook_path"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().replace("\\", "/")
    return None


def _mutated_files_from_calls(tcs: list[dict[str, Any]]) -> set[str]:
    paths: set[str] = set()
    for tc in tcs:
        if not _is_mutating_call(tc):
            continue
        path = _file_path_from_call(tc)
        if path:
            paths.add(path)
        if _tool_name(tc) in SHELL_TOOLS:
            args = _call_args(tc)
            command = str(args.get("command") or args.get("cmd") or "")
            for token in PATH_TOKEN_RE.findall(command):
                if not token.startswith(("/tmp/", "tmp/")):
                    paths.add(token.replace("\\", "/"))
    return paths


def _mutated_files(messages: list[dict[str, Any]]) -> set[str]:
    paths: set[str] = set()
    for msg in messages:
        if isinstance(msg, dict) and msg.get("role") == "assistant":
            paths.update(_mutated_files_from_calls(_tool_calls(msg)))
    return paths


def _structured_file_paths_from_calls(tcs: list[dict[str, Any]]) -> set[str]:
    """Paths touched by structured Write/Edit calls (shell path tokens are excluded)."""
    paths: set[str] = set()
    for tc in tcs:
        if _tool_name(tc) in SHELL_TOOLS or not _is_mutating_call(tc):
            continue
        path = _file_path_from_call(tc)
        if path:
            paths.add(path)
    return paths


def _has_recovery_context(messages: list[dict[str, Any]], idx: int) -> bool:
    # Only the contiguous tool results immediately before this assistant turn
    # belong to the action it is reacting to; an older recovered error must not
    # keep later routine turns in `recover`.
    for k in range(idx - 1, -1, -1):
        msg = messages[k]
        if not isinstance(msg, dict) or msg.get("role") != "tool":
            break
        if msg.get("is_error") or FAILURE_HINT_RE.search(str(msg.get("content") or "")):
            return True
    return False


def _complexity_level(prompt: str) -> str:
    if T3_PROMPT_RE.search(prompt):
        return "T3"
    if T2_PROMPT_RE.search(prompt):
        return "T2"
    return "T0"


def label_turns(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Label each assistant turn with T0-T3, phase and transition (deterministic)."""
    prompt = task_prompt_text(messages)
    complexity = _complexity_level(prompt)
    labels: list[dict[str, Any]] = []
    prev_tier: str | None = None
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        tcs = _tool_calls(msg)
        mutating = any(_is_mutating_call(tc) for tc in tcs)
        structured_files = _structured_file_paths_from_calls(tcs)
        has_prior_tool = any(
            isinstance(m, dict) and m.get("role") == "tool" for m in messages[:idx]
        )
        has_prior_assistant = any(
            isinstance(m, dict) and m.get("role") == "assistant" for m in messages[:idx]
        )
        recovery = _has_recovery_context(messages, idx)
        is_verify = any(
            _tool_name(tc) in SHELL_TOOLS
            and VERIFY_COMMAND_RE.search(
                str(_call_args(tc).get("command") or _call_args(tc).get("cmd") or "")
            )
            for tc in tcs
        )
        if recovery:
            tier = "T3" if complexity == "T3" and mutating else "T2"
            phase = "recover"
        elif mutating:
            tier = "T3" if complexity == "T3" or len(structured_files) >= 3 else "T2"
            phase = "execute"
        elif is_verify:
            tier, phase = "T2", "execute"
        elif tcs:
            tier = "T1"
            phase = "execute"
        elif not has_prior_tool and not has_prior_assistant:
            if complexity == "T3":
                tier, phase = "T3", "initial_plan"
            elif complexity == "T2":
                tier, phase = "T2", "initial_plan"
            else:
                tier, phase = "T0", "execute"
        else:
            tier, phase = "T1", "execute"
        if (
            phase != "recover"
            and (tier == "T3" or complexity == "T3")
            and not has_prior_tool
            and not has_prior_assistant
        ):
            phase = "initial_plan"
        if prev_tier is None:
            transition = "none"
        elif TIER_ORDER[tier] > TIER_ORDER[prev_tier]:
            transition = "escalate"
        elif TIER_ORDER[tier] < TIER_ORDER[prev_tier]:
            transition = "de-escalate"
        else:
            transition = "none"
        labels.append({
            "message_index": idx,
            "train": bool(msg.get("train")),
            "task_tier": tier,
            "tier_phase": phase,
            "tier_transition": transition,
        })
        prev_tier = tier
    return labels


def _taste_score(messages: list[dict[str, Any]]) -> int:
    prompt = task_prompt_text(messages)
    strong = {m.group(0).lower() for m in TASTE_STRONG_RE.finditer(prompt)}
    moderate = {m.group(0).lower() for m in TASTE_MODERATE_RE.finditer(prompt)}
    moderate -= {m for m in moderate if any(m in s for s in strong)}
    score = 2 * len(strong) + len(moderate)
    mutated = _mutated_files(messages)
    if any(TASTE_PATH_EXT_RE.fullmatch(p) for p in mutated):
        score += 1
    if any(
        isinstance(m, dict) and m.get("role") == "assistant"
        and any(_tool_name(tc) in {"ReadImage", "read_image"} for tc in _tool_calls(m))
        for m in messages
    ) or any(isinstance(m, dict) and m.get("images") for m in messages):
        score += 2
    return score


def classify_task_family(
    messages: list[dict[str, Any]],
    *,
    benchmark: bool,
    benchmark_pack: str | None,
) -> str:
    if benchmark_pack in TASTE_BENCHMARK_PACKS:
        return "taste_frontend_3d"
    if benchmark_pack in OTHER_WEAK_BENCHMARK_PACKS:
        return "other_weak_area"
    if SWE_CONTEXT_RE.search(task_prompt_text(messages)):
        return "swe_deep_codebase"
    if _taste_score(messages) >= TASTE_SCORE_THRESHOLD:
        return "taste_frontend_3d"
    if benchmark and benchmark_pack == "other-benchmark":
        return "other_weak_area"
    return "swe_deep_codebase"


def infer_effort(
    messages: list[dict[str, Any]],
    metadata: dict[str, Any],
    *,
    benchmark_pack: str | None,
) -> tuple[str, str]:
    """Return (effort, evidence). Never use model/effort as a Tier feature."""
    # Only explicit source evidence counts. `reasoning_effort` (top-level) and
    # a generic metadata `effort` tag are training-policy fields, not source proof.
    explicit = str(metadata.get("source_effort") or "").strip().lower()
    if explicit and explicit != "unknown":
        return explicit, str(metadata.get("effort_evidence") or f"metadata:{explicit}")
    model = str(metadata.get("model") or "").strip().lower()
    if model.startswith("claude-fable-5-2"):
        return "high", "policy:fable-5-2-high"
    if model.startswith("claude-opus-5-6"):
        probe = _probe_text(messages)
        match = re.search(r"Frontend-Benchmark[\\/]+o(\d+)", probe, re.I)
        if match:
            task_id = int(match.group(1))
            if 1 <= task_id <= 5:
                return "high", f"path:Frontend-Benchmark:o{task_id:02d}"
            if 6 <= task_id <= 35:
                return "xhigh", f"path:Frontend-Benchmark:o{task_id:02d}"
        if benchmark_pack in {
            "Awwwards-Benchmark",
            "Underspecified-Benchmark",
        }:
            return "xhigh", f"path:{benchmark_pack}"
    return "unknown", "unknown"


def annotate_example(
    example: dict[str, Any],
    *,
    benchmark: bool = False,
    benchmark_pack: str | None = None,
) -> dict[str, Any]:
    """Return an annotated copy; never mutates the input example or its metadata."""
    messages = example.get("messages") or []
    meta = dict(example.get("metadata") or {})
    meta_pack = str(meta.get("benchmark_pack") or "").strip() or None
    meta_benchmark = str(meta.get("source_kind") or "").strip().lower() == "benchmark"
    pack = benchmark_pack or meta_pack or detect_benchmark_pack(messages)
    is_benchmark = (
        bool(benchmark) or meta_benchmark or bool(pack) or bool(is_benchmark_messages(messages))
    )
    if is_benchmark and not pack:
        pack = "other-benchmark"
    if not is_benchmark:
        pack = None
    source_model = str(meta.get("model") or "").strip()
    if not source_model:
        for msg in messages:
            if isinstance(msg, dict) and msg.get("role") == "assistant" and msg.get("model"):
                source_model = str(msg["model"])
                break
    source_model = source_model or "unknown"
    effort, effort_evidence = infer_effort(
        messages, {**meta, "model": source_model}, benchmark_pack=pack,
    )
    family = classify_task_family(messages, benchmark=is_benchmark, benchmark_pack=pack)
    turns = label_turns(messages)
    taught = [t for t in turns if t["train"]] or turns
    if taught:
        primary = max(taught, key=lambda t: (TIER_ORDER[t["task_tier"]], -t["message_index"]))
        task_tier = primary["task_tier"]
        tier_phase = primary["tier_phase"]
        tier_transition = primary["tier_transition"]
    else:
        task_tier = tier_phase = tier_transition = None
    out_meta = {
        **meta,
        "source_kind": "benchmark" if is_benchmark else "real_project",
        "source_model": source_model,
        "effort": effort,
        "source_effort": effort,
        "effort_evidence": effort_evidence,
        "task_family": family,
        "primary_quota_group": "taste_frontend_3d" if family == "taste_frontend_3d" else "swe_behavior",
        "benchmark_pack": pack,
        "task_tier": task_tier,
        "tier_phase": tier_phase,
        "tier_transition": tier_transition,
        "tier_turns": turns,
    }
    return {**example, "metadata": out_meta}
