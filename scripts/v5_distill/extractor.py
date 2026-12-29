"""Session turn extractor, Priority Tier A / Pilot 30 classifier, and causal prefix compactor.

Matches `scripts/03_filter_rebalance.py`'s exact session ID hash and compaction
parameters (`keep_results=3`, `max_tool_result_chars=3000`,
`max_old_argument_chars=400`, `keep_images=6`) while preserving strict causality
(`[turn 1 .. turn t-1]` only).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .blindness import sanitize_obj_for_blind_teacher, sanitize_text_for_blind_teacher
from .gates import ELLIPSIS_PROGRESS_RE, PERIOD_STATUS_LINE_RE, max_narrator_prefix_run

TARGET_MODELS = ("claude-opus-5-6", "claude-fable-5-2")
OPUS55_MODEL_SUBSTR = "claude-opus-5-5"
WRITE_TOOLS = {"Write", "write", "write_file", "apply_patch", "Edit", "edit", "edit_file"}
EDIT_ONLY_TOOLS = {"Edit", "edit", "edit_file", "apply_patch"}
BOOKKEEPING_OR_NOISE_TOOLS = {
    "Monitor",
    "TaskStop",
    "ToolSearch",
    "TodoWrite",
    "todowrite",
    "update_focus",
    "update_steps",
    "SubagentHandback",
    "SendMessage",
    "PushNotification",
    "ReadNotifications",
}
POLL_BASH_RE = re.compile(
    r"^(?:\s*sleep\s+\d+(?:\.\d+)?\s*;?\s*)+$|\b(?:until|while)\s+[^\n]{0,200}\bdo\s+sleep\s+\d+|^\s*echo ok\s*$",
    re.IGNORECASE,
)
CUDA_RESEARCH_RE = re.compile(
    r"mip-research|cuda-mathbackend|Dynamic-KVCache|\b[A-Za-z0-9_]+\.cu\b|\bnvcc\b",
    re.IGNORECASE,
)
THAI_RE = re.compile(r"[\u0E00-\u0E7F]")
BENCHMARK_PACK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Frontend-Benchmark", re.compile(r"Opus 5\.6[\\/]+Frontend-Benchmark[\\/]", re.I)),
    ("Underspecified-Benchmark", re.compile(r"Opus 5\.6[\\/]+Underspecified-Benchmark[\\/]", re.I)),
    ("Reasoning-Benchmark", re.compile(r"Opus 5\.6[\\/]+Reasoning-Benchmark[\\/]", re.I)),
    ("Awwwards-Benchmark", re.compile(r"Opus 5\.6[\\/]+Awwwards-Benchmark[\\/]", re.I)),
    ("Fable 5.2 Benchmark", re.compile(r"Fable 5\.2[\\/]+Benchmark[\\/]", re.I)),
    ("Claude Creativity-Benchmark", re.compile(r"Claude-Creativity-Benchmark", re.I)),
    ("STRATA Architectural", re.compile(r"STRATA - Architectural", re.I)),
)
BENCHMARK_PROMPT_RE = re.compile(
    "|".join(f"(?:{pattern.pattern})" for _, pattern in BENCHMARK_PACK_PATTERNS),
    re.IGNORECASE,
)


def benchmark_probe_text(messages: list[dict[str, Any]]) -> str:
    """The first four user messages; the single source for benchmark path detection."""
    users = [
        str(m.get("content") or "")
        for m in messages
        if isinstance(m, dict) and m.get("role") == "user"
    ]
    return "\n".join(users[:4])


def is_benchmark_messages(messages: list[dict[str, Any]]) -> bool:
    """True when the first four user messages look like a benchmark/eval-path session."""
    return bool(BENCHMARK_PROMPT_RE.search(benchmark_probe_text(messages)))


FAILURE_HINT_RE = re.compile(
    r"(?:<tool_use_error>|Traceback \(most recent call last\)|Error:|Exception:|exit code:? [1-9]|FAILED\b)",
    re.IGNORECASE,
)


def compute_session_id(messages: list[dict[str, Any]]) -> str:
    """Exact same collision-resistant 16-hex session fingerprint used in scripts/03_filter_rebalance.py."""
    if not messages:
        return "0000000000000000"
    users, assts = [], []
    for m in messages:
        role = m.get("role")
        if role == "user":
            c = m.get("content") or ""
            if not isinstance(c, str):
                c = json.dumps(c, ensure_ascii=False)
            users.append(c[:4000])
        elif role == "assistant":
            c = m.get("content") or ""
            if not isinstance(c, str):
                c = json.dumps(c, ensure_ascii=False)
            tcs = m.get("tool_calls") or []
            assts.append((c[:1200], json.dumps(tcs, ensure_ascii=False)[:2000], len(tcs)))
        if len(users) >= 3 and len(assts) >= 3:
            break
    payload = [len(messages), users[:3], assts[:3]]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def compute_legacy_session_id(messages: list[dict[str, Any]]) -> str:
    """The pre-v5.2 SHA-256(first user message)[:16] id used by v5/v5.1 queues and v4 split files."""
    if not messages:
        return "0000000000000000"
    first_content = messages[0].get("content") or ""
    if not isinstance(first_content, str):
        first_content = json.dumps(first_content, ensure_ascii=False)
    return hashlib.sha256(first_content.encode("utf-8")).hexdigest()[:16]


def make_turn_key(session_id: str, msg_index: int, reasoning_content: str) -> str:
    """Stable turn key that works for both tool-calling and tool-free turns."""
    digest = hashlib.sha256((reasoning_content or "").encode("utf-8")).hexdigest()[:12]
    return f"{session_id}::m{msg_index}::{digest}"


def is_target_model(model: str) -> bool:
    low = (model or "").lower()
    return any(t in low for t in TARGET_MODELS)


def is_opus55_model(model: str) -> bool:
    return OPUS55_MODEL_SUBSTR in (model or "").lower()


def _is_v51_val_session(sid: str) -> bool:
    """Deterministic 10% session-level holdout for v5.1 Opus 5.5 long-horizon eval."""
    h = int(hashlib.sha256(f"v5.1-holdout:{sid}".encode("utf-8")).hexdigest()[:8], 16)
    return (h % 10) == 0


def _turn_action_failed(messages: list[dict[str, Any]], msg_index: int) -> bool:
    """Return True if the immediate tool result(s) for assistant turn `msg_index` report a failure.

    Matches `scripts/03_filter_rebalance.py` ("train on repairs, not on failed actions"):
    a failed tool call is masked `train=false` by 03, so backfilling `<think>` on it wastes
    compute and risks hindsight-hedging bias. We train on the recovery turn that follows it.
    """
    for k in range(msg_index + 1, len(messages)):
        role = messages[k].get("role")
        if role == "tool":
            if FAILURE_HINT_RE.search(str(messages[k].get("content") or "")):
                return True
        else:
            break
    return False


def _is_polling_or_empty_shell(tool_calls: list[dict[str, Any]]) -> bool:
    if not tool_calls:
        return True
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "")
        if name in BOOKKEEPING_OR_NOISE_TOOLS:
            continue
        if name in ("Bash", "PowerShell", "bash", "exec_command", "shell_command", "run_command"):
            args = fn.get("arguments")
            command = _command_text(args)
            if command.strip() and not _is_bash_polling(command):
                return False
        else:
            return False
    return True


BASH_FILE_HACK_RE = re.compile(
    r"sed\s+-i\b|cat\s+<<|Set-Content|Out-File|"
    r"python(?:3)?\s+-c\s+[^\n]*(?:open\([^)]*['\"](?:w|a|wb|ab)|write_text\(|write_bytes\(|Path\([^)]*\)\.write(?:_text|_bytes)?\()",
    re.IGNORECASE,
)
SCRATCH_PATH_RE = re.compile(
    r"(?:^|[\s'\"=])(?:[^\s'\"=]*[\\/](?:tmp|temp|scratch|agent-work)[\\/]|"
    r"(?:tmp|temp|scratch|agent-work)[\\/]|[^\s'\"=]*\.output\b)",
    re.IGNORECASE,
)


def _command_text(args: Any) -> str:
    """The command a shell tool was given, whether arguments are a mapping or serialized JSON."""
    if isinstance(args, dict):
        for key in ("command", "cmd", "script"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                return value
        return json.dumps(args, ensure_ascii=False)
    if isinstance(args, str):
        stripped = args.strip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                for key in ("command", "cmd", "script"):
                    value = parsed.get(key)
                    if isinstance(value, str) and value.strip():
                        return value
        return args
    return json.dumps(args, ensure_ascii=False)


def _is_bash_polling(args: Any) -> bool:
    """Only a standalone sleep/wait loop is polling; a real command with a sleep prefix is work."""
    return bool(POLL_BASH_RE.search(_command_text(args)))


def _is_bash_file_hack(args: Any) -> bool:
    """A repo mutation through a shell, not a probe command or a write into scratch/temp output."""
    command = _command_text(args)
    return bool(BASH_FILE_HACK_RE.search(command)) and not bool(SCRATCH_PATH_RE.search(command))


def _extract_opus55_long_horizon(
    *,
    input_jsonl: Path,
    v4_dir: Path | None,
    train_only: bool,
    max_turns: int | None,
    max_session_turns: int = 70,
    max_bash_ratio: float = 0.70,
    max_cuda_share: float = 0.55,
    exclude_sessions: set[str] | None = None,
    min_edits: int = 0,
    rank_by_roi: bool = False,
    source_batch: str = "v5_1_star_backfill",
    scope_label: str = "opus55_long_horizon",
    model_matcher: Callable[[str], bool] | None = None,
    allow_thai_prose: bool = False,
    exclude_benchmark: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Whole-session structured-Edit selector for zero-thinking Opus 5.5/5.6/Fable coding sessions.

    Golden Rule (Zero Empty `<think></think>` Prefix Gaps):
    - Selects COMPLETE, cleanly-finished zero-think Opus 5.5 sessions (`<= 70` assistant turns)
      and backfills EVERY working turn from Turn 1 -> End (1-2 sentences for routine `Read`/`Grep`,
      full depth for `Edit`/`Write`/`Error Recovery`), so Qwen4 never sees empty `<think></think>`
      prefix chains that trigger `P(</think>)` thinking-skip collapse.
    - Hard quality filters:
      1. Cleanly finished (`SubagentHandback` or final visible reply >= 40 chars, not interrupted).
      2. Structured Edit discipline: `Edit/Write >= 2`, `bash_ratio <= 0.70`, and `bash_file_hacks < Edit/Write`
         (blocks `sed -i` / `python -c` / `cat <<` tool-habit leakage).
      3. Forces `source_lang = "en"` and skips Thai visible prose turns (03 policy for Opus 5.5),
         unless `allow_thai_prose` is set for target-model zero-think backfill.
      4. Excludes v4 val sessions AND reserves a deterministic 10% v5.1 holdout split.
    """
    train_s, val_s = load_v4_split_sessions(v4_dir)
    target_budget = max_turns if (max_turns is not None and max_turns > 0) else 1000
    matches_model = model_matcher or is_opus55_model

    sessions_scanned = 0
    sessions_opus55 = 0
    sessions_eligible = 0
    sessions_held_out_val = 0
    sessions_excluded_benchmark = 0
    session_bundles: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    with input_jsonl.open("r", encoding="utf-8", errors="replace") as f:
        for line_idx, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            sessions_scanned += 1
            rec = json.loads(line)
            meta = rec.get("metadata") or {}
            model = str(meta.get("model") or "")
            if not matches_model(model):
                continue
            sessions_opus55 += 1
            msgs = rec.get("messages") or []
            if exclude_benchmark and is_benchmark_messages(msgs):
                sessions_excluded_benchmark += 1
                continue
            assts = [m for m in msgs if isinstance(m, dict) and m.get("role") == "assistant"]
            if not assts or len(assts) > max_session_turns:
                continue
            # Pure zero-think sessions only (no mixed partial sessions)
            if any((m.get("reasoning_content") or "").strip() for m in assts):
                continue

            sid = compute_session_id(msgs)
            legacy_sid = compute_legacy_session_id(msgs)
            if exclude_sessions and (sid in exclude_sessions or legacy_sid in exclude_sessions):
                continue
            if sid in val_s or legacy_sid in val_s:
                sessions_held_out_val += 1
                continue
            split = "v5_1_val" if _is_v51_val_session(legacy_sid) else (
                "train" if sid in train_s or legacy_sid in train_s else "opus55_train"
            )
            if train_only and split == "v5_1_val":
                sessions_held_out_val += 1
                continue

            # Filter 1: Clean completion (`SubagentHandback` or substantive final reply)
            last_asst = assts[-1]
            last_tcs = [str((tc.get("function") or {}).get("name") or "") for tc in (last_asst.get("tool_calls") or []) if isinstance(tc, dict)]
            last_vis = str(last_asst.get("content") or "").strip()
            finished = (
                any(name in ("SubagentHandback", "StructuredOutput") for name in last_tcs)
                or (len(last_vis) >= 40 and "[Request interrupted" not in last_vis)
            )
            if not finished:
                continue

            # Session-level tool discipline & domain stats
            first_user = next(
                (str(m.get("content") or "").strip() for m in msgs if m.get("role") == "user" and len(str(m.get("content") or "").strip()) > 10 and not str(m.get("content") or "").strip().startswith("<")),
                "",
            )
            probe_text = "\n".join(str(m.get("content") or "")[:600] for m in msgs[:30])
            is_cuda_domain = bool(CUDA_RESEARCH_RE.search(probe_text))
            prompt_thai = bool(THAI_RE.search(first_user))
            is_underspec = 0 < len(first_user) < 300

            ew_calls = 0
            edit_calls = 0
            grep_calls = 0
            bash_calls = 0
            bash_file_hacks = 0
            tot_tool_calls = 0
            edited_files: set[str] = set()
            repo_counts: dict[str, int] = {}
            for m in assts:
                for tc in m.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    fn = str((tc.get("function") or {}).get("name") or "")
                    tot_tool_calls += 1
                    args = (tc.get("function") or {}).get("arguments")
                    arg_str = json.dumps(args, ensure_ascii=False) if isinstance(args, dict) else str(args or "")
                    for repo_name in re.findall(r"<REPO>/([^/\\\"\s;]+)", arg_str):
                        repo_counts[repo_name] = repo_counts.get(repo_name, 0) + 1
                    if fn in WRITE_TOOLS:
                        ew_calls += 1
                        if fn in EDIT_ONLY_TOOLS:
                            edit_calls += 1
                        for fp in _extract_target_file_paths([tc], WRITE_TOOLS):
                            edited_files.add(fp)
                    elif fn in ("Grep", "Glob", "grep", "glob"):
                        grep_calls += 1
                    elif fn in ("Bash", "PowerShell", "bash"):
                        bash_calls += 1
                        if _is_bash_file_hack(args):
                            bash_file_hacks += 1

            # Filter 2: Structured Edit discipline. Narrow repo-mutating Bash calls count as
            # mutation evidence, but a session where shell hacks outnumber structured edits is dropped.
            mutation_evidence = ew_calls + bash_file_hacks
            if mutation_evidence < 2 or mutation_evidence < min_edits:
                continue
            if bash_file_hacks > ew_calls:
                continue
            bash_ratio = bash_calls / max(1, tot_tool_calls)
            if bash_ratio > max_bash_ratio:
                continue
            dominant_repo = max(repo_counts.items(), key=lambda kv: kv[1])[0] if repo_counts else "unknown"
            is_mip_repo = dominant_repo.lower().startswith("mip-research")

            # Collect ALL working turns from Turn 1 -> End of this whole session (0 empty prefix gaps!)
            whole_turns: list[dict[str, Any]] = []
            for m_idx, m in enumerate(msgs):
                if not isinstance(m, dict) or m.get("role") != "assistant":
                    continue
                t_model = str(m.get("model") or model)
                if not matches_model(t_model):
                    continue
                tcs = m.get("tool_calls") or []
                vis = str(m.get("content") or "").strip()
                # Skip turns with Thai visible prose (03 marks Opus 5.5 Thai prose failed: policy)
                if vis and THAI_RE.search(vis) and not allow_thai_prose:
                    continue
                if tcs:
                    if _is_polling_or_empty_shell(tcs):
                        continue
                    info = classify_turn(msgs, m_idx)
                    tns = set(info["tool_names"])
                    if not tns or tns.issubset(BOOKKEEPING_OR_NOISE_TOOLS):
                        continue
                else:
                    # Final EN closing reply (no tool calls)
                    if len(vis) < 40:
                        continue
                    info = classify_turn(msgs, m_idx)
                    tns = set()

                is_edit = bool(tns & EDIT_ONLY_TOOLS)
                is_ew = bool(tns & WRITE_TOOLS)
                is_inspect = bool(tns & {"Read", "read", "read_file", "view_file", "Grep", "grep", "Glob", "glob"}) and not is_ew
                has_pre_narr = len(vis) >= 20
                action_failed = _turn_action_failed(msgs, m_idx)

                tkey = make_turn_key(sid, m_idx, "")
                if tkey in seen_keys:
                    continue
                bucket = (
                    "surgical_edit"
                    if is_edit
                    else (
                        "write_or_create"
                        if is_ew
                        else (
                            "error_recovery"
                            if info["is_recovery"]
                            else ("routine_inspect" if is_inspect else ("closing_reply" if not tcs else "verify_command"))
                        )
                    )
                )
                whole_turns.append(
                    {
                        "turn_key": tkey,
                        "session_id": sid,
                        "session_line": line_idx,
                        "msg_index": m_idx,
                        "split": split,
                        "tier": "tier_a" if (is_edit or info["write_chars"] >= 2000 or info["is_recovery"]) else "tier_b",
                        "bucket": bucket,
                        "source_lang": (
                            "th"
                            if allow_thai_prose and (prompt_thai or (vis and THAI_RE.search(vis)))
                            else "en"
                        ),
                        "orig_chars": 0,
                        "write_chars": info["write_chars"],
                        "status_lines": 0,
                        "narrator_prefix_run": 0,
                        "prefix_images": info["prefix_images"],
                        "immediate_image": info["immediate_image"],
                        "is_recovery": info["is_recovery"],
                        "has_tool_calls": bool(tcs),
                        "tool_names": info["tool_names"],
                        "is_edit": is_edit,
                        "is_ew": is_ew,
                        "has_pre_narration": has_pre_narr,
                        "action_failed": action_failed,
                        "is_cuda_domain": is_cuda_domain,
                        "prompt_thai": prompt_thai,
                        "backfill_mode": "star_action_grounded",
                        "source_batch": source_batch,
                    }
                )

            if len(whole_turns) < 3:
                continue
            sessions_eligible += 1
            recs = sum(1 for x in whole_turns if x["is_recovery"])
            edits = sum(1 for x in whole_turns if x["is_edit"])
            session_cat = (
                "error_fix_verify"
                if recs >= 2
                else ("multi_file" if len(edited_files) >= 3 else ("thai_prompt_swe" if prompt_thai else ("underspec_swe" if is_underspec else "general_swe")))
            )
            if rank_by_roi:
                roi = (edit_calls * 2.5 + recs * 3.0 + grep_calls * 1.5 + len(edited_files) * 1.5) / max(1, len(whole_turns))
                score: tuple[Any, ...] = (1 if not is_mip_repo else 0, round(roi, 4), edit_calls + recs, -len(whole_turns))
            else:
                # Favor compact, rich, edit-heavy, error-recovery whole sessions
                score = (
                    (1 if not is_cuda_domain else 0),
                    min(recs, 10) * 3 + min(edits, 15) * 2 + min(len(edited_files), 8) * 2 + (3 if prompt_thai else 0),
                    -len(whole_turns),
                )
            session_bundles.append(
                {
                    "session_id": sid,
                    "session_line": line_idx,
                    "is_cuda_domain": is_mip_repo if rank_by_roi else is_cuda_domain,
                    "dominant_repo": dominant_repo,
                    "category": session_cat,
                    "bash_ratio": round(bash_ratio, 3),
                    "edited_files": len(edited_files),
                    "score": score,
                    "turns": whole_turns,
                }
            )

    # Pick WHOLE sessions up to target_budget (preferring non-CUDA / non-mip-research first)
    non_cuda = sorted([b for b in session_bundles if not b["is_cuda_domain"]], key=lambda b: b["score"], reverse=True)
    cuda = sorted([b for b in session_bundles if b["is_cuda_domain"]], key=lambda b: b["score"], reverse=True)
    cuda_turn_cap = int(target_budget * max_cuda_share)
    slack = 0 if rank_by_roi else 25

    selected: list[dict[str, Any]] = []
    chosen_sessions: list[dict[str, Any]] = []
    cuda_turns_used = 0

    for pool, is_cuda_pool in ((non_cuda, False), (cuda, True)):
        for b in pool:
            n_t = len(b["turns"])
            if len(selected) > 0 and len(selected) + n_t > target_budget + slack:
                continue
            if is_cuda_pool and cuda_turns_used > 0 and cuda_turns_used + n_t > cuda_turn_cap + slack:
                continue
            chosen_sessions.append(b)
            for t in b["turns"]:
                if t["turn_key"] not in seen_keys:
                    seen_keys.add(t["turn_key"])
                    selected.append(t)
                    if is_cuda_pool:
                        cuda_turns_used += 1
            if len(selected) >= target_budget:
                break

    selected.sort(key=lambda x: (x["session_line"], x["msg_index"]))
    if max_turns is not None and max_turns > 0 and len(selected) > max_turns + 40:
        selected = selected[:max_turns]

    cat_counts: dict[str, int] = {}
    for b in chosen_sessions:
        cat_counts[b["category"]] = cat_counts.get(b["category"], 0) + len(b["turns"])

    stats = {
        "scope": scope_label,
        "selection_mode": "behavioral_roi_whole_sessions" if rank_by_roi else "whole_clean_structured_edit_sessions",
        "sessions_scanned": sessions_scanned,
        "sessions_opus55": sessions_opus55,
        "sessions_eligible_whole_clean": sessions_eligible,
        "sessions_held_out_val": sessions_held_out_val,
        "sessions_excluded_benchmark": sessions_excluded_benchmark,
        "exclude_benchmark": exclude_benchmark,
        "selected_sessions": len(chosen_sessions),
        "selected_turns": len(selected),
        "edit_turns": sum(1 for c in selected if c["is_edit"]),
        "edit_or_write_turns": sum(1 for c in selected if c["is_ew"]),
        "recovery_turns": sum(1 for c in selected if c["is_recovery"]),
        "thai_prompt_turns": sum(1 for c in selected if c["prompt_thai"]),
        "cuda_domain_turns": sum(1 for c in selected if c["is_cuda_domain"]),
        "cuda_domain_share": round(sum(1 for c in selected if c["is_cuda_domain"]) / max(1, len(selected)), 4),
        "session_categories_turns": cat_counts,
        "buckets": {
            b: sum(1 for c in selected if c["bucket"] == b)
            for b in ("surgical_edit", "write_or_create", "error_recovery", "routine_inspect", "verify_command", "closing_reply")
        },
        "thai_turns": sum(1 for c in selected if c["source_lang"] == "th"),
    }
    return selected, stats


def detect_source_lang(text: str) -> str:
    return "th" if THAI_RE.search(text or "") else "en"


def load_v4_split_sessions(v4_dir: Path | None) -> tuple[set[str], set[str]]:
    """Return (train_sessions, val_sessions) from a processed_r2g_v4 directory. No directory named: two empty sets."""
    if not v4_dir:
        return set(), set()
    missing = [f for f in ("train.jsonl", "val.jsonl") if not (v4_dir / f).is_file()]
    if missing:  # empty sets here would put validation sessions in the queue without a word
        raise FileNotFoundError(f"{v4_dir} has no {' and no '.join(missing)}")
    train_s: set[str] = set()
    val_s: set[str] = set()
    for fname, target in (("train.jsonl", train_s), ("val.jsonl", val_s)):
        p = v4_dir / fname
        with p.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                sid = (rec.get("metadata") or {}).get("session")
                if sid:
                    target.add(str(sid))
    return train_s, val_s


def classify_turn(messages: list[dict[str, Any]], msg_index: int) -> dict[str, Any]:
    """Compute Priority Tier A flags, bucket label, write payload size, and visual flags."""
    msg = messages[msg_index]
    rc = (msg.get("reasoning_content") or "").strip()
    tcs = msg.get("tool_calls") or []

    # Check write payload size
    write_chars = 0
    tool_names: list[str] = []
    for tc in tcs:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "")
        if name:
            tool_names.append(name)
        if name in WRITE_TOOLS:
            args = fn.get("arguments")
            if isinstance(args, str):
                write_chars += len(args)
            elif isinstance(args, dict):
                write_chars += len(json.dumps(args, ensure_ascii=False))

    # Count progress lines and consecutive narrator prefix runs
    n_ellipsis = len(ELLIPSIS_PROGRESS_RE.findall(rc))
    n_period_status = len(PERIOD_STATUS_LINE_RE.findall(rc))
    n_status_lines = n_ellipsis + n_period_status
    pref_run, _ = max_narrator_prefix_run(rc)

    # Check if images appear in causal prefix 0..msg_index-1 (or immediately prior tool output)
    prefix_images = 0
    immediate_image = False
    for k in range(msg_index):
        imgs = messages[k].get("images") or []
        if imgs:
            prefix_images += len(imgs)
            if k >= msg_index - 3:
                immediate_image = True

    # Check if immediately preceding tool output contains an error/failure (recovery bucket)
    is_recovery = False
    for k in range(max(0, msg_index - 3), msg_index):
        if messages[k].get("role") == "tool" and FAILURE_HINT_RE.search(str(messages[k].get("content") or "")):
            is_recovery = True
            break

    is_large_write = write_chars >= 4000
    is_tier_a = is_large_write or (pref_run >= 5) or (n_status_lines >= 3)

    if n_status_lines >= 3 or pref_run >= 5 or is_large_write:
        bucket = "heavy_planning_or_status"
    elif immediate_image or prefix_images > 0:
        bucket = "multimodal_visual"
    elif is_recovery:
        bucket = "error_recovery"
    else:
        bucket = "routine"

    return {
        "tier": "tier_a" if is_tier_a else "tier_b",
        "bucket": bucket,
        "source_lang": detect_source_lang(rc),
        "orig_chars": len(rc),
        "write_chars": write_chars,
        "status_lines": n_status_lines,
        "narrator_prefix_run": pref_run,
        "prefix_images": prefix_images,
        "immediate_image": immediate_image,
        "is_recovery": is_recovery,
        "has_tool_calls": bool(tcs),
        "tool_names": tool_names,
    }


def _truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = limit // 2
    tail = limit // 4
    omitted = len(text) - head - tail
    return f"{text[:head]}\n...[omitted {omitted} chars]...\n{text[-tail:]}"


def _format_tool_calls(tool_calls: list[dict[str, Any]], max_arg_chars: int | None = None) -> str:
    parts: list[str] = []
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "tool")
        args = fn.get("arguments")
        if isinstance(args, dict):
            args_str = json.dumps(args, ensure_ascii=False)
        else:
            args_str = str(args or "")
        if max_arg_chars is not None and len(args_str) > max_arg_chars:
            args_str = _truncate_text(args_str, max_arg_chars)
        parts.append(f"{name}({args_str})")
    return "\n".join(parts)


@dataclass
class TurnContext:
    history_text: str
    action_text: str
    decision_notes: str
    task_prompt_excerpt: str
    image_paths: list[Path]
    future_lookahead_text: str = ""
    action_kind: str = "other"
    pinned_reads: int = 0


def _extract_target_file_paths(tool_calls: list[dict[str, Any]], tool_filter: set[str]) -> list[str]:
    paths: list[str] = []
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        name = str(fn.get("name") or "")
        if name not in tool_filter:
            continue
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {}
        if isinstance(args, dict):
            for key in ("file_path", "path", "TargetFile", "filename"):
                val = args.get(key)
                if isinstance(val, str) and val.strip():
                    paths.append(val.strip().replace("\\", "/"))
                    break
    return paths


def _classify_action_kind(messages: list[dict[str, Any]], msg_index: int) -> str:
    cur = messages[msg_index]
    tcs = cur.get("tool_calls") or []
    tns = {str((tc.get("function") or {}).get("name") or "") for tc in tcs if isinstance(tc, dict)}
    for k in range(max(0, msg_index - 3), msg_index):
        if messages[k].get("role") == "tool" and FAILURE_HINT_RE.search(str(messages[k].get("content") or "")):
            return "error_recovery"
    if tns & WRITE_TOOLS:
        return "edit_write"
    if tns & {"Read", "read", "read_file", "view_file", "Grep", "grep", "Glob", "glob"}:
        return "inspect"
    if tns:
        return "command"
    return "reply"


def build_future_lookahead_context(
    messages: list[dict[str, Any]],
    msg_index: int,
    *,
    blind_sanitize: bool = True,
    max_steps: int = 10,
    max_lookahead_chars: int = 8000,
) -> str:
    """Build sanitized privileged lookahead `[msg_index+1 .. final_reply_before_next_user_task]`.

    Stops BEFORE the next substantive user prompt so lookahead stays strictly within
    the current user task. Used ONLY by Stage 1A (never shown to Stage 1B blind auditor,
    Stage 2 Qwen4, or Stage 3B Judge).
    """
    def _clean(s: str) -> str:
        return sanitize_text_for_blind_teacher(s) if blind_sanitize else s

    future_chunks: list[str] = []
    final_reply = ""
    steps_taken = 0

    for k in range(msg_index + 1, len(messages)):
        m = messages[k]
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "")
        if role == "user":
            txt = str(m.get("content") or "").strip()
            # Stop at the next substantive user request (skip harness tags/image notices)
            if len(txt) >= 15 and not txt.startswith(("<", "[Image:", "[SYSTEM")):
                break
            continue
        if role == "assistant":
            vis = _clean(str(m.get("content") or "").strip())
            tcs = m.get("tool_calls") or []
            if vis and not tcs:
                final_reply = vis
            if steps_taken < max_steps:
                lines = [f"[Future Step +{k - msg_index} | AGENT]"]
                if tcs:
                    tc_san = sanitize_obj_for_blind_teacher(tcs) if blind_sanitize else tcs
                    lines.append("Calls: " + _format_tool_calls(tc_san, max_arg_chars=240))
                if vis:
                    lines.append("Reply: " + _truncate_text(vis, 350))
                future_chunks.append("\n".join(lines))
                steps_taken += 1
        elif role == "tool" and steps_taken <= max_steps:
            txt = str(m.get("content") or "")
            if FAILURE_HINT_RE.search(txt):
                future_chunks.append(f"[Future Step +{k - msg_index} | TOOL_ERROR]\n{_clean(_truncate_text(txt, 400))}")

    if final_reply:
        future_chunks.append(f"[Final Assistant Reply To User (Task Conclusion)]\n{_truncate_text(final_reply, 2500)}")

    joined = "\n\n".join(future_chunks)
    if len(joined) > max_lookahead_chars:
        # Preserve earliest immediate steps + final reply to user
        if final_reply:
            tail = f"[Final Assistant Reply To User (Task Conclusion)]\n{_truncate_text(final_reply, 2200)}"
            head_budget = max(1500, max_lookahead_chars - len(tail) - 80)
            joined = f"{joined[:head_budget]}\n...[middle future steps omitted]...\n\n{tail}"
        else:
            joined = _truncate_text(joined, max_lookahead_chars)
    return joined


def build_causal_turn_context(
    messages: list[dict[str, Any]],
    msg_index: int,
    *,
    images_dir: Path | None = None,
    accepted_overrides: dict[int, str] | None = None,
    blind_sanitize: bool = True,
    keep_results: int = 3,
    max_tool_result_chars: int = 3000,
    max_old_argument_chars: int = 400,
    keep_images: int = 6,
    max_history_chars: int = 48000,
    include_future_lookahead: bool = False,
    pin_target_file_reads: bool = True,
) -> TurnContext:
    """Build compacted strictly causal context `[0 .. msg_index-1]` + turn `msg_index` action.

    If `accepted_overrides` maps earlier `msg_index -> rewritten_think`, those
    updated thoughts replace the old summaries in `[0 .. msg_index-1]` to prevent
    causal drift across turns `t -> t+1`.

    If `pin_target_file_reads=True`, any earlier `Read` tool output for a file currently
    being modified by `Edit`/`Write` at `msg_index` is pinned into `keep_tool_set` so
    compaction never hides the surrounding code of the file being edited.
    """
    overrides = accepted_overrides or {}
    prefix = messages[:msg_index]
    tool_indices = [k for k, m in enumerate(prefix) if m.get("role") == "tool"]
    keep_tool_set = set(tool_indices[-keep_results:]) if keep_results > 0 else set()
    recent_cutoff = tool_indices[-keep_results] if len(tool_indices) > keep_results else 0

    # Pin most recent Read output of any file targeted by Edit/Write at turn `msg_index`
    pinned_reads = 0
    if pin_target_file_reads and msg_index < len(messages):
        target_paths = _extract_target_file_paths(messages[msg_index].get("tool_calls") or [], WRITE_TOOLS)
        if target_paths:
            read_tools = {"Read", "read", "read_file", "view_file"}
            target_basenames = {p.rsplit("/", 1)[-1].lower() for p in target_paths}
            target_fulls = {p.lower() for p in target_paths}
            matched_targets: set[str] = set()
            for k in range(msg_index - 1, -1, -1):
                if pinned_reads >= 2:
                    break
                m = prefix[k]
                if m.get("role") != "assistant":
                    continue
                read_paths = _extract_target_file_paths(m.get("tool_calls") or [], read_tools)
                for rp in read_paths:
                    r_low = rp.lower()
                    r_base = r_low.rsplit("/", 1)[-1]
                    if (r_low in target_fulls or r_base in target_basenames) and r_base not in matched_targets:
                        # Find the matching tool output immediately after this assistant turn
                        for t_i in range(k + 1, min(msg_index, k + 5)):
                            if prefix[t_i].get("role") == "tool":
                                if t_i not in keep_tool_set:
                                    keep_tool_set.add(t_i)
                                    pinned_reads += 1
                                matched_targets.add(r_base)
                                break
                        break

    # Collect image paths from causal prefix (most recent `keep_images` images)
    raw_img_rel: list[str] = []
    for k, m in enumerate(prefix):
        for img in m.get("images") or []:
            if isinstance(img, dict) and img.get("path"):
                raw_img_rel.append(str(img["path"]))
    selected_img_rel = raw_img_rel[-keep_images:] if keep_images > 0 else []
    image_paths: list[Path] = []
    if images_dir:
        for rel in selected_img_rel:
            cand = images_dir / rel
            if cand.exists():
                image_paths.append(cand)

    def _clean_str(s: str) -> str:
        return sanitize_text_for_blind_teacher(s) if blind_sanitize else s

    # Build task prompt excerpt (first substantive user turn)
    first_user = next((str(m.get("content") or "") for m in prefix if m.get("role") == "user" and str(m.get("content") or "").strip()), "")
    task_prompt_excerpt = _clean_str(first_user[:2500])

    # Format causal prefix messages
    chunks: list[str] = []
    for k, m in enumerate(prefix):
        role = str(m.get("role") or "unknown")
        if role == "user":
            txt = _clean_str(_truncate_text(str(m.get("content") or ""), 6000))
            chunks.append(f"[Step {k} | USER]\n{txt}")
        elif role == "assistant":
            rc = overrides.get(k, str(m.get("reasoning_content") or ""))
            rc_clean = _clean_str(_truncate_text(rc, 2000)) if rc.strip() else ""
            vis = _clean_str(_truncate_text(str(m.get("content") or ""), 2500))
            tcs = m.get("tool_calls") or []
            arg_lim = max_old_argument_chars if k < recent_cutoff else 2000
            tc_san = sanitize_obj_for_blind_teacher(tcs) if blind_sanitize else tcs
            tc_str = _format_tool_calls(tc_san, max_arg_chars=arg_lim) if tc_san else ""
            lines = [f"[Step {k} | AGENT]"]
            if rc_clean:
                lines.append(f"Thought: {rc_clean}")
            if tc_str:
                lines.append(f"Calls:\n{tc_str}")
            if vis:
                lines.append(f"Reply: {vis}")
            chunks.append("\n".join(lines))
        elif role == "tool":
            if k in keep_tool_set:
                txt = _clean_str(_truncate_text(str(m.get("content") or ""), max_tool_result_chars))
            else:
                txt = "[earlier tool output compacted]"
            img_tag = f" [attached {len(m.get('images') or [])} image(s)]" if m.get("images") else ""
            chunks.append(f"[Step {k} | TOOL_RESULT{img_tag}]\n{txt}")

    history_text = "\n\n".join(chunks)
    if len(history_text) > max_history_chars:
        # Always preserve the opening user request + most recent causal suffix
        opening = chunks[0] if chunks else ""
        tail_budget = max(4000, max_history_chars - len(opening) - 120)
        history_text = f"{opening}\n\n...[earlier intermediate steps omitted for budget]...\n\n{history_text[-tail_budget:]}"

    # Format turn `msg_index` exact outgoing action
    cur = messages[msg_index]
    cur_tcs = cur.get("tool_calls") or []
    cur_tcs_san = sanitize_obj_for_blind_teacher(cur_tcs) if blind_sanitize else cur_tcs
    cur_vis = _clean_str(_truncate_text(str(cur.get("content") or ""), 4000))
    act_parts: list[str] = []
    if cur_tcs_san:
        act_parts.append("Tool Calls:\n" + _format_tool_calls(cur_tcs_san, max_arg_chars=8000))
    if cur_vis:
        act_parts.append("Visible Reply:\n" + cur_vis)
    action_text = "\n\n".join(act_parts) if act_parts else "(empty action)"

    # Brief decision notes (sanitized; ellipsis progress lines stripped so Stage 1 doesn't parrot them)
    raw_rc = str(cur.get("reasoning_content") or "").strip()
    stripped_rc = ELLIPSIS_PROGRESS_RE.sub("", raw_rc).strip() or raw_rc
    decision_notes = _clean_str(stripped_rc)

    action_kind = _classify_action_kind(messages, msg_index)
    future_lookahead_text = (
        build_future_lookahead_context(messages, msg_index, blind_sanitize=blind_sanitize)
        if include_future_lookahead
        else ""
    )

    return TurnContext(
        history_text=history_text,
        action_text=action_text,
        decision_notes=decision_notes,
        task_prompt_excerpt=task_prompt_excerpt,
        image_paths=image_paths,
        future_lookahead_text=future_lookahead_text,
        action_kind=action_kind,
        pinned_reads=pinned_reads,
    )


def _load_excluded_sessions(exclude_queues: list[Path] | None) -> set[str]:
    out: set[str] = set()
    for qp in exclude_queues or []:
        if not qp.exists():
            continue
        with qp.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                sid = str(row.get("session_id") or "")
                if sid:
                    out.add(sid)
    return out


def extract_queue(
    *,
    input_jsonl: Path,
    scope: str = "pilot30",
    v4_dir: Path | None = None,
    train_only: bool = True,
    max_turns: int | None = None,
    exclude_queues: list[Path] | None = None,
    exclude_benchmark: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract ordered, deduplicated target thinking turns from normalized sessions.

    `scope`:
      - `pilot30`: 30 stratified train-only turns (8 routine EN/TH, 8 recovery, 7 multimodal, 7 heavy/status)
      - `tier_a`: Priority Tier A turns (large writes & 5+ narrator runs / 3+ status lines)
      - `all`: All eligible Opus 5.6 + Fable 5.2 thinking turns
      - `opus55_long_horizon`: Cluster-aware selective STaR backfill turns from zero-think Opus 5.5 coding sessions
      - `opus55_behavioral_roi`: High-ROI whole-session Edit + Error-Recovery backfill from remaining Opus 5.5 sessions
      - `zerothink_target`: Zero-think Opus 5.6 / Fable 5.2 sessions queued for Stage 1/2 backfill
    """
    excluded = _load_excluded_sessions(exclude_queues)
    if scope == "opus55_long_horizon":
        return _extract_opus55_long_horizon(
            input_jsonl=input_jsonl,
            v4_dir=v4_dir,
            train_only=train_only,
            max_turns=max_turns,
            max_session_turns=200,
            min_edits=2,
            exclude_sessions=excluded,
            exclude_benchmark=exclude_benchmark,
        )
    if scope == "zerothink_target":
        return _extract_opus55_long_horizon(
            input_jsonl=input_jsonl,
            v4_dir=v4_dir,
            train_only=train_only,
            max_turns=max_turns,
            max_session_turns=200,
            exclude_sessions=excluded,
            min_edits=2,
            source_batch="v5_2_zerothink",
            scope_label="zerothink_target",
            model_matcher=is_target_model,
            allow_thai_prose=True,
            exclude_benchmark=exclude_benchmark,
        )
    if scope == "opus55_behavioral_roi":
        return _extract_opus55_long_horizon(
            input_jsonl=input_jsonl,
            v4_dir=v4_dir,
            train_only=train_only,
            max_turns=max_turns or 900,
            max_session_turns=200,
            max_bash_ratio=0.78,
            max_cuda_share=0.75,
            exclude_sessions=excluded,
            min_edits=3,
            rank_by_roi=True,
            source_batch="v5_1_behavioral_roi",
            scope_label="opus55_behavioral_roi",
            exclude_benchmark=exclude_benchmark,
        )

    train_s, val_s = load_v4_split_sessions(v4_dir)
    all_candidates: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    sessions_scanned = 0
    sessions_matched = 0
    sessions_excluded_benchmark = 0

    with input_jsonl.open("r", encoding="utf-8", errors="replace") as f:
        for line_idx, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            sessions_scanned += 1
            rec = json.loads(line)
            meta = rec.get("metadata") or {}
            model = str(meta.get("model") or "")
            if not is_target_model(model):
                continue
            msgs = rec.get("messages") or []
            if exclude_benchmark and is_benchmark_messages(msgs):
                sessions_excluded_benchmark += 1
                continue
            sid = compute_session_id(msgs)
            legacy_sid = compute_legacy_session_id(msgs)

            split = "unknown"
            if train_s or val_s:
                if sid in val_s or legacy_sid in val_s:
                    split = "val"
                elif sid in train_s or legacy_sid in train_s:
                    split = "train"
                else:
                    split = "unused_in_v4"

            if scope == "pilot30" and (train_s or val_s) and split != "train":
                continue
            if train_only and (train_s or val_s) and split == "val":
                continue

            sessions_matched += 1
            for m_idx, m in enumerate(msgs):
                if not isinstance(m, dict) or m.get("role") != "assistant":
                    continue
                rc = (m.get("reasoning_content") or "").strip()
                if not rc:
                    continue
                t_model = str(m.get("model") or model)
                if not is_target_model(t_model):
                    continue
                tkey = make_turn_key(sid, m_idx, rc)
                if tkey in seen_keys:
                    continue
                seen_keys.add(tkey)
                info = classify_turn(msgs, m_idx)
                all_candidates.append(
                    {
                        "turn_key": tkey,
                        "session_id": sid,
                        "session_line": line_idx,
                        "msg_index": m_idx,
                        "split": split,
                        **info,
                    }
                )

    if scope == "tier_a":
        selected = [c for c in all_candidates if c["tier"] == "tier_a"]
    elif scope == "pilot30":
        selected = _select_stratified_pilot30(all_candidates)
    elif scope == "all":
        selected = list(all_candidates)
    else:
        raise ValueError(f"Unknown scope {scope!r}; expected one of: pilot30, tier_a, all")

    # Sort causally by (session_line, msg_index) for sequential KV-cache reuse
    selected.sort(key=lambda x: (x["session_line"], x["msg_index"]))
    if max_turns is not None and max_turns > 0:
        selected = selected[:max_turns]

    stats = {
        "scope": scope,
        "sessions_scanned": sessions_scanned,
        "sessions_matched": sessions_matched,
        "sessions_excluded_benchmark": sessions_excluded_benchmark,
        "exclude_benchmark": exclude_benchmark,
        "total_candidates": len(all_candidates),
        "tier_a_candidates": sum(1 for c in all_candidates if c["tier"] == "tier_a"),
        "selected_turns": len(selected),
        "selected_sessions": len({c["session_id"] for c in selected}),
        "buckets": {
            b: sum(1 for c in selected if c["bucket"] == b)
            for b in ("routine", "error_recovery", "multimodal_visual", "heavy_planning_or_status")
        },
        "thai_turns": sum(1 for c in selected if c["source_lang"] == "th"),
    }
    return selected, stats


def _select_stratified_pilot30(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Select 30 diverse train-only turns across the 4 Pilot buckets."""
    quotas = {
        "routine": 8,
        "error_recovery": 8,
        "multimodal_visual": 7,
        "heavy_planning_or_status": 7,
    }
    picked: list[dict[str, Any]] = []
    picked_keys: set[str] = set()

    for bucket, target_n in quotas.items():
        pool = [c for c in candidates if c["bucket"] == bucket and c["turn_key"] not in picked_keys]
        if bucket == "heavy_planning_or_status":
            pool.sort(key=lambda x: (x["status_lines"], x["narrator_prefix_run"], x["write_chars"]), reverse=True)
        elif bucket == "multimodal_visual":
            pool.sort(key=lambda x: (x["immediate_image"], x["prefix_images"], x["orig_chars"]), reverse=True)
        elif bucket == "routine":
            # Ensure Thai turns are represented inside the routine bucket (up to 3)
            th_pool = [c for c in pool if c["source_lang"] == "th"]
            en_pool = [c for c in pool if c["source_lang"] != "th"]
            pool = _interleave_diverse_sessions(th_pool, limit=min(3, target_n)) + _interleave_diverse_sessions(
                en_pool, limit=target_n
            )
        else:
            pool = _interleave_diverse_sessions(pool, limit=target_n * 2)

        chosen = _interleave_diverse_sessions(pool, limit=target_n)
        for item in chosen:
            if item["turn_key"] not in picked_keys:
                picked.append(item)
                picked_keys.add(item["turn_key"])

    # Top up to 30 if any bucket was undersized
    if len(picked) < 30:
        for c in candidates:
            if c["turn_key"] not in picked_keys:
                picked.append(c)
                picked_keys.add(c["turn_key"])
                if len(picked) >= 30:
                    break
    return picked


def _interleave_diverse_sessions(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Prefer at most 1 item per session first so Pilot spans many diverse sessions."""
    out: list[dict[str, Any]] = []
    seen_s: set[str] = set()
    overflow: list[dict[str, Any]] = []
    for it in items:
        if len(out) >= limit:
            break
        sid = it["session_id"]
        if sid not in seen_s:
            seen_s.add(sid)
            out.append(it)
        else:
            overflow.append(it)
    for it in overflow:
        if len(out) >= limit:
            break
        out.append(it)
    return out
