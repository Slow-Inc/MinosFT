"""Autonomous resumable orchestrator for MinosFT v5 blind-roleplay self-distillation.

Coordinates:
- Pre-Flight Blindness Verification (0-API-call dry audit across an entire queue)
- Sequential per-session causal execution (`t = 1..k`) with running history updates
- Stage 1: Blind In-Character Reverse-Explanation (Teacher) -> `stage1_reasoning` + `key_points[]`
- Stage 2: Base `Qwen4-35B-A3B` VL on-policy rewrite (supports Standard & Escalation modes)
- Stage 3A: Tier 1 Deterministic Gate + Context-Aware Non-EN/CJK Self-Review (`deepseek-v4.1-flash`)
- Stage 3B: Multimodal Rubric Judge (`deepseek-v4.1-flash` 1241) + Judge Feedback Self-Review
- Retry loop (`max_retries = 3`) + DPO `(chosen 9–10, rejected <7)` harvesting + Fallback queue
- Random `10–15%` Main Teacher blind spot-check calibration (`calibration_audit.jsonl`)
- Lossless `apply` back to normalized sessions before `scripts/03_filter_rebalance.py`
"""
from __future__ import annotations

import json
import random
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .blindness import SANITIZE_RULES, BlindnessViolationError, assert_teacher_blind, find_blindness_leaks
from .extractor import build_causal_turn_context, compute_legacy_session_id, compute_session_id, make_turn_key
from .gates import detect_unexpected_scripts, detect_unseen_symbols, run_tier1_gates
from .prompts import (
    HINDSIGHT_AUDIT_SCHEMA,
    JUDGE_JSON_SCHEMA,
    LANG_SELF_REVIEW_SCHEMA,
    STAGE1_JSON_SCHEMA,
    build_judge_messages,
    build_language_self_review_messages,
    build_stage1_dev_qa_messages,
    build_stage1_hindsight_audit_messages,
    build_stage1_messages,
    build_stage1_star_backfill_messages,
    build_stage1_style_normalize_messages,
    build_stage2_messages,
    is_guardrail_refusal,
    normalize_judge_result,
    parse_json_object,
)
from .providers import LLMProvider


@dataclass
class PipelineConfig:
    mode: str = "standard"  # "standard" or "escalation"
    stage1_only: bool = False  # Run Stage 1 blind Teacher only (async batch mode)
    star_lookahead: bool = False  # Strict Causal default (OFF); opt-in flag for A/B testing privileged lookahead
    skip_stage1_style_norm: bool = False  # Keep raw Mode 1B Dev Q&A output when testing Stage 1 without a live Judge
    workers: int = 1  # Max parallel worker threads for --stage1-only async batch execution
    min_workers: int = 2  # AIMD floor when API timeouts / 429s occur
    error_retry_passes: int = 2  # Low-concurrency end-of-batch recovery passes for failed turns
    max_retries: int = 3
    calibration_rate: float = 0.15
    calibration_seed: int = 42
    images_dir: Path | None = None
    keep_results: int = 3
    max_tool_result_chars: int = 3000
    max_old_argument_chars: int = 400
    keep_images: int = 6
    sft_weight_high: float = 1.0  # scores 9-10
    sft_weight_mid: float = 0.65  # scores 7-8
    base_temperature: float = 0.8


class AdaptiveConcurrencyController:
    """AIMD concurrency gate that backs off automatically on concurrency timeouts / HTTP 429s.

    - Multiplicative decrease: on any timeout/overload signal, halves active concurrency limit
      (down to `min_limit`) and enforces a short shared cooldown pause so threads stop piling on.
    - Additive increase: after `ramp_every` consecutive clean completions, increases active limit
      by +1 up to `max_limit`.
    """

    def __init__(
        self,
        max_limit: int,
        min_limit: int = 2,
        ramp_every: int = 15,
        cooldown_range: tuple[float, float] = (5.0, 12.0),
    ) -> None:
        self.max_limit = max(1, int(max_limit))
        self.min_limit = max(1, min(int(min_limit), self.max_limit))
        self.current_limit = self.max_limit
        self.ramp_every = max(1, int(ramp_every))
        self.cooldown_range = cooldown_range
        self._in_flight = 0
        self._clean_streak = 0
        self._cooldown_until = 0.0
        self._last_throttle_at = 0.0
        self.throttle_events = 0
        self._cond = threading.Condition()

    def acquire(self) -> None:
        while True:
            with self._cond:
                now = time.monotonic()
                wait_cd = self._cooldown_until - now
                if wait_cd > 0:
                    self._cond.wait(timeout=wait_cd)
                    continue
                if self._in_flight < self.current_limit:
                    self._in_flight += 1
                    return
                self._cond.wait(timeout=1.0)

    def release(self) -> None:
        with self._cond:
            self._in_flight = max(0, self._in_flight - 1)
            self._cond.notify_all()

    def on_success(self) -> None:
        with self._cond:
            self._clean_streak += 1
            if self.current_limit < self.max_limit and self._clean_streak >= self.ramp_every:
                old = self.current_limit
                self.current_limit = min(self.max_limit, self.current_limit + 1)
                self._clean_streak = 0
                print(
                    f"[Throttle] clean streak -> ramping active slots {old} -> {self.current_limit}",
                    file=sys.stderr,
                    flush=True,
                )
                self._cond.notify_all()

    def on_throttle(self, reason: str = "timeout") -> None:
        with self._cond:
            now = time.monotonic()
            # Debounce simultaneous signals within 3s so 16 threads don't halve limit 16 times at once
            if now - self._last_throttle_at < 3.0:
                return
            self._last_throttle_at = now
            self.throttle_events += 1
            self._clean_streak = 0
            old = self.current_limit
            self.current_limit = max(self.min_limit, self.current_limit // 2)
            cd = random.uniform(*self.cooldown_range)
            self._cooldown_until = max(self._cooldown_until, now + cd)
            print(
                f"[Throttle] {reason} -> slots {old} -> {self.current_limit}, cooldown {cd:.1f}s "
                f"(events={self.throttle_events})",
                file=sys.stderr,
                flush=True,
            )
            self._cond.notify_all()


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _load_sessions_by_line(input_jsonl: Path, needed_lines: set[int]) -> dict[int, dict[str, Any]]:
    sessions: dict[int, dict[str, Any]] = {}
    if not needed_lines:
        return sessions
    max_needed = max(needed_lines)
    with input_jsonl.open("r", encoding="utf-8", errors="replace") as f:
        for idx, line in enumerate(f):
            if idx > max_needed:
                break
            if idx in needed_lines:
                sessions[idx] = json.loads(line)
    return sessions


def verify_blindness_on_queue(
    *,
    input_jsonl: Path,
    queue: list[dict[str, Any]],
    images_dir: Path | None = None,
) -> dict[str, Any]:
    """Run Layer-2 sanitizer + Layer-4 Blindness Firewall on 100% of queued turns (0 API calls)."""
    needed = {int(item["session_line"]) for item in queue}
    sessions = _load_sessions_by_line(input_jsonl, needed)
    checked = 0
    blocked: list[dict[str, Any]] = []

    for item in queue:
        rec = sessions.get(int(item["session_line"]))
        if not rec:
            continue
        is_star = item.get("backfill_mode") == "star_action_grounded"
        ctx = build_causal_turn_context(
            rec.get("messages") or [],
            int(item["msg_index"]),
            images_dir=images_dir,
            blind_sanitize=True,
            include_future_lookahead=is_star,
        )
        checked += 1
        try:
            if is_star:
                build_stage1_star_backfill_messages(
                    ctx.history_text,
                    ctx.action_text,
                    source_lang=str(item.get("source_lang") or "en"),
                    has_images=bool(ctx.image_paths),
                    sanitized_future_lookahead=ctx.future_lookahead_text,
                    action_kind=ctx.action_kind,
                )
                build_stage1_hindsight_audit_messages(
                    ctx.history_text,
                    ctx.action_text,
                    draft_reasoning="Dry audit placeholder reasoning.",
                    draft_key_points=["Dry audit placeholder point"],
                    action_kind=ctx.action_kind,
                )
            else:
                build_stage1_messages(
                    ctx.history_text,
                    ctx.action_text,
                    ctx.decision_notes,
                    source_lang=str(item.get("source_lang") or "en"),
                    has_images=bool(ctx.image_paths),
                    action_kind=ctx.action_kind,
                )
        except BlindnessViolationError as exc:
            blocked.append({"turn_key": item["turn_key"], "leaks": exc.leaks})

    return {
        "checked": checked,
        "passed": checked - len(blocked),
        "blocked": len(blocked),
        "blocked_samples": blocked[:10],
    }


def _run_context_aware_language_review(
    *,
    judge_provider: LLMProvider,
    task_prompt_excerpt: str,
    text_role: str,
    expected_lang: str,
    text: str,
) -> tuple[str, dict[str, Any] | None]:
    """Detect unexpected non-EN/CJK scripts and let deepseek-v4.1-flash self-review in context."""
    det = detect_unexpected_scripts(text, expected_lang=expected_lang)
    if not det.flagged:
        return text, None

    sys_p, usr_p = build_language_self_review_messages(
        task_prompt_excerpt=task_prompt_excerpt,
        text_role=text_role,
        expected_lang=expected_lang,
        flagged_scripts=det.scripts,
        flagged_snippets=det.snippets,
        original_text=text,
    )
    resp = judge_provider.generate(
        system_prompt=sys_p,
        user_prompt=usr_p,
        json_schema=LANG_SELF_REVIEW_SCHEMA,
        max_tokens=3072,
        temperature=0.1,
    )
    parsed = parse_json_object(resp.text)
    intentional = bool(parsed.get("intentional", False))
    revised = str(parsed.get("revised_text") or "").strip() or text
    final_text = text if intentional else revised
    meta = {
        "role": text_role,
        "flagged_scripts": det.scripts,
        "flagged_snippets": det.snippets[:5],
        "intentional": intentional,
        "reason": str(parsed.get("reason") or "").strip(),
        "changed": final_text != text,
    }
    return final_text, meta


def _run_stage1b_hindsight_audit(
    *,
    auditor_provider: LLMProvider,
    ctx_history: str,
    ctx_action: str,
    draft_reasoning: str,
    draft_key_points: list[str],
    action_kind: str,
) -> tuple[str, list[str], dict[str, Any]]:
    """Run 0ms Deterministic Unseen-Symbol Gate + strictly BLIND Stage 1B 3-Rule Causal Auditor."""
    det_before = detect_unseen_symbols(draft_reasoning, ctx_history, ctx_action)
    sys_p, usr_p = build_stage1_hindsight_audit_messages(
        sanitized_history_text=ctx_history,
        sanitized_action_text=ctx_action,
        draft_reasoning=draft_reasoning,
        draft_key_points=draft_key_points,
        action_kind=action_kind,
        unseen_symbols=det_before.all_unseen if det_before.flagged else None,
    )
    resp = auditor_provider.generate(
        system_prompt=sys_p,
        user_prompt=usr_p,
        json_schema=HINDSIGHT_AUDIT_SCHEMA,
        max_tokens=4096,
        temperature=0.15,
    )
    parsed = parse_json_object(resp.text)
    leaked = bool(parsed.get("hindsight_leak", False))
    calib_fail = bool(parsed.get("calibration_fail", False))
    action_echo = bool(parsed.get("action_echo", False))
    needs_fix = leaked or calib_fail or action_echo
    leaked_claims = [str(c).strip() for c in (parsed.get("leaked_claims") or []) if str(c).strip()]
    rev_r = str(parsed.get("revised_reasoning") or "").strip() or draft_reasoning
    rev_kps = [str(p).strip() for p in (parsed.get("revised_key_points") or []) if str(p).strip()] or draft_key_points
    final_r = rev_r if needs_fix else draft_reasoning
    final_kps = rev_kps if needs_fix else draft_key_points
    det_after = detect_unseen_symbols(final_r, ctx_history, ctx_action)
    meta = {
        "hindsight_leak": leaked,
        "calibration_fail": calib_fail,
        "action_echo": action_echo,
        "unseen_symbols_before": det_before.all_unseen,
        "unseen_symbols_after": det_after.all_unseen,
        "leaked_claims": leaked_claims,
        "revised": needs_fix and (final_r != draft_reasoning),
        "raw_stage1a_chars": len(draft_reasoning),
        "audited_chars": len(final_r),
        "provider": resp.provider_name,
        "latency_ms": resp.latency_ms,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "reasoning_tokens": resp.reasoning_tokens,
        "cost_usd": resp.cost_usd,
    }
    return final_r, final_kps, meta


def _run_stage1_blind(
    *,
    teacher_provider: LLMProvider,
    judge_provider: LLMProvider,
    ctx_history: str,
    ctx_action: str,
    ctx_notes: str,
    ctx_task_prompt: str,
    ctx_images: list[Path],
    source_lang: str,
    skip_style_norm: bool = False,
    star_backfill: bool = False,
    ctx_future_lookahead: str = "",
    action_kind: str = "edit_write",
) -> dict[str, Any]:
    """Execute Stage 1 blind in-character reverse-explanation behind the Blindness Firewall.

    For `star_backfill=True` (v5.1), Stage 1A may receive a privileged sanitized future
    lookahead `[t+1..final_reply]` to infer true multi-step intent, and a separate strictly
    BLIND Stage 1B Hindsight Auditor (`judge_provider`, seeing ONLY `[1..t-1] + action_t`)
    immediately strips any future-knowledge leakage before Stage 2 sees it.
    """
    if star_backfill:
        sys_p, usr_p = build_stage1_star_backfill_messages(
            ctx_history,
            ctx_action,
            source_lang=source_lang,
            has_images=bool(ctx_images),
            sanitized_future_lookahead=ctx_future_lookahead,
            action_kind=action_kind,
        )
    else:
        sys_p, usr_p = build_stage1_messages(
            ctx_history,
            ctx_action,
            ctx_notes,
            source_lang=source_lang,
            has_images=bool(ctx_images),
            action_kind=action_kind,
        )
    assert_teacher_blind({"system": sys_p, "user": usr_p})
    resp = teacher_provider.generate(
        system_prompt=sys_p,
        user_prompt=usr_p,
        images=ctx_images,
        json_schema=STAGE1_JSON_SCHEMA,
        max_tokens=4096,
        temperature=0.35,
        reasoning_effort="high",
    )

    if not is_guardrail_refusal(resp.text, resp.stop_reason):
        try:
            parsed = parse_json_object(resp.text)
            reasoning = str(parsed.get("reasoning") or "").strip()
            key_points = [str(p).strip() for p in (parsed.get("key_points") or []) if str(p).strip()]
            if reasoning and key_points:
                raw_stage1a_reasoning = reasoning
                hindsight_audit: dict[str, Any] | None = None
                extra_in = extra_out = extra_rsn = extra_lat = 0
                extra_cost = 0.0
                if star_backfill:
                    reasoning, key_points, hindsight_audit = _run_stage1b_hindsight_audit(
                        auditor_provider=judge_provider,
                        ctx_history=ctx_history,
                        ctx_action=ctx_action,
                        draft_reasoning=reasoning,
                        draft_key_points=key_points,
                        action_kind=action_kind,
                    )
                    extra_in = int(hindsight_audit.get("input_tokens") or 0)
                    extra_out = int(hindsight_audit.get("output_tokens") or 0)
                    extra_rsn = int(hindsight_audit.get("reasoning_tokens") or 0)
                    extra_lat = int(hindsight_audit.get("latency_ms") or 0)
                    extra_cost = float(hindsight_audit.get("cost_usd") or 0.0)

                # Run context-aware non-EN/CJK/script self-review on Stage 1 output too
                reasoning_clean, s1_lang_review = _run_context_aware_language_review(
                    judge_provider=judge_provider,
                    task_prompt_excerpt=ctx_task_prompt,
                    text_role="stage1_reasoning",
                    expected_lang=source_lang,
                    text=reasoning,
                )
                orig_chars = max(1, len(ctx_notes))
                mode_name = (
                    "star_lookahead_audited"
                    if (star_backfill and ctx_future_lookahead.strip())
                    else ("star_causal_audited" if star_backfill else "blind_roleplay")
                )
                res_obj: dict[str, Any] = {
                    "reasoning": reasoning_clean,
                    "key_points": key_points,
                    "stage1_mode": mode_name,
                    "action_kind": action_kind,
                    "used_future_lookahead": bool(star_backfill and ctx_future_lookahead.strip()),
                    "hindsight_audit": hindsight_audit,
                    "guardrail_fallback": False,
                    "stage1_lang_review": s1_lang_review,
                    "provider": resp.provider_name,
                    "latency_ms": resp.latency_ms + extra_lat,
                    "input_tokens": resp.input_tokens + extra_in,
                    "output_tokens": resp.output_tokens + extra_out,
                    "reasoning_tokens": resp.reasoning_tokens + extra_rsn,
                    "cost_usd": round(float(resp.cost_usd or 0.0) + extra_cost, 6),
                    "provider_internal_reasoning_chars": len(resp.reasoning or ""),
                    "stage1_reasoning_chars": len(reasoning_clean),
                    "orig_notes_chars": len(ctx_notes),
                    "expansion_ratio": round(len(reasoning_clean) / orig_chars, 3),
                }
                if hindsight_audit and hindsight_audit.get("revised"):
                    res_obj["raw_stage1a_reasoning"] = raw_stage1a_reasoning
                return res_obj
        except ValueError:
            pass

    # Guardrail refusal or false-positive persona refusal -> Mode 1B: Natural Dev Q&A (ZERO prompt injection)
    qa_sys, qa_usr = build_stage1_dev_qa_messages(
        ctx_history,
        ctx_action,
        ctx_notes,
        source_lang=source_lang,
        has_images=bool(ctx_images),
    )
    assert_teacher_blind({"system": qa_sys, "user": qa_usr})
    qa_resp = teacher_provider.generate(
        system_prompt=qa_sys,
        user_prompt=qa_usr,
        images=ctx_images,
        json_schema=STAGE1_JSON_SCHEMA,
        max_tokens=4096,
        temperature=0.35,
        reasoning_effort="high",
    )
    if is_guardrail_refusal(qa_resp.text, qa_resp.stop_reason):
        raise RuntimeError(f"Stage 1B Dev Q&A also refused: {qa_resp.text[:240]!r}")

    qa_parsed = parse_json_object(qa_resp.text)
    qa_reasoning = str(qa_parsed.get("reasoning") or "").strip()
    qa_kps = [str(p).strip() for p in (qa_parsed.get("key_points") or []) if str(p).strip()]
    if not qa_reasoning or not qa_kps:
        raise ValueError("Stage 1B Dev Q&A output missing non-empty `reasoning` or `key_points`.")

    if skip_style_norm:
        return {
            "reasoning": qa_reasoning,
            "key_points": qa_kps,
            "stage1_mode": "dev_qa_natural_raw",
            "guardrail_fallback": True,
            "dev_qa_raw_reasoning": qa_reasoning,
            "provider": qa_resp.provider_name,
            "latency_ms": resp.latency_ms + qa_resp.latency_ms,
            "input_tokens": resp.input_tokens + qa_resp.input_tokens,
            "output_tokens": resp.output_tokens + qa_resp.output_tokens,
        }

    # Stage 1.5: Normalize Dev Q&A explanation into first-person reasoning style via deepseek-v4.1-flash
    norm_sys, norm_usr = build_stage1_style_normalize_messages(
        dev_qa_reasoning=qa_reasoning,
        dev_qa_key_points=qa_kps,
        action_text=ctx_action,
        source_lang=source_lang,
    )
    norm_resp = judge_provider.generate(
        system_prompt=norm_sys,
        user_prompt=norm_usr,
        json_schema=STAGE1_JSON_SCHEMA,
        max_tokens=4096,
        temperature=0.2,
    )
    norm_parsed = parse_json_object(norm_resp.text)
    norm_reasoning = str(norm_parsed.get("reasoning") or "").strip() or qa_reasoning
    norm_kps = [str(p).strip() for p in (norm_parsed.get("key_points") or []) if str(p).strip()] or qa_kps

    # Context-aware non-EN/CJK self-review on DeepSeek's style-normalized Stage 1.5 output
    norm_reasoning, norm_lang_review = _run_context_aware_language_review(
        judge_provider=judge_provider,
        task_prompt_excerpt=ctx_task_prompt,
        text_role="stage1_style_normalized",
        expected_lang=source_lang,
        text=norm_reasoning,
    )

    return {
        "reasoning": norm_reasoning,
        "key_points": norm_kps,
        "stage1_mode": "dev_qa_natural_deepseek_normalized",
        "guardrail_fallback": True,
        "dev_qa_raw_reasoning": qa_reasoning,
        "style_norm_provider": norm_resp.provider_name,
        "style_norm_lang_review": norm_lang_review,
        "provider": qa_resp.provider_name,
        "latency_ms": resp.latency_ms + qa_resp.latency_ms + norm_resp.latency_ms,
        "input_tokens": resp.input_tokens + qa_resp.input_tokens + norm_resp.input_tokens,
        "output_tokens": resp.output_tokens + qa_resp.output_tokens + norm_resp.output_tokens,
    }


def _run_stage3b_judge(
    *,
    judge_provider: LLMProvider,
    ctx_history: str,
    ctx_action: str,
    ctx_task_prompt: str,
    ctx_images: list[Path],
    stage1_reasoning: str,
    key_points: list[str],
    candidate_think: str,
    source_lang: str,
    blind_calibration: bool = False,
    star_backfill: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Run multimodal Judge (`claude-haiku-5-5` / `deepseek-v4.1-flash`) or blind Teacher Calibration audit."""
    sys_p, usr_p = build_judge_messages(
        ctx_history,
        ctx_action,
        stage1_reasoning,
        key_points,
        candidate_think,
        source_lang=source_lang,
        has_images=bool(ctx_images),
        blind_calibration=blind_calibration,
        star_backfill=star_backfill,
    )
    resp = judge_provider.generate(
        system_prompt=sys_p,
        user_prompt=usr_p,
        images=ctx_images,
        json_schema=JUDGE_JSON_SCHEMA,
        max_tokens=2048,
        temperature=0.1,
    )
    norm = normalize_judge_result(parse_json_object(resp.text))
    norm["provider"] = resp.provider_name
    norm["latency_ms"] = resp.latency_ms

    # Context-aware self-review on Judge's own feedback so accidental CJK never leaks into retry prompts
    fb_review: dict[str, Any] | None = None
    if not blind_calibration and norm["feedback"]:
        clean_fb, fb_review = _run_context_aware_language_review(
            judge_provider=judge_provider,
            task_prompt_excerpt=ctx_task_prompt,
            text_role="judge_feedback",
            expected_lang="en",
            text=norm["feedback"],
        )
        norm["feedback"] = clean_fb
    return norm, fb_review


def run_pipeline(
    *,
    input_jsonl: Path,
    queue: list[dict[str, Any]],
    out_dir: Path,
    teacher_provider: LLMProvider,
    base_provider: LLMProvider,
    judge_provider: LLMProvider,
    calibration_provider: LLMProvider | None = None,
    config: PipelineConfig | None = None,
) -> dict[str, Any]:
    """Run the complete autonomous resumable v5 guided self-distillation pipeline."""
    cfg = config or PipelineConfig()
    out_dir.mkdir(parents=True, exist_ok=True)

    p_stage1 = out_dir / "stage1.jsonl"
    p_s1_err = out_dir / "stage1_errors.jsonl"
    p_attempts = out_dir / "stage2_attempts.jsonl"
    p_accepted = out_dir / "accepted.jsonl"
    p_dpo = out_dir / "dpo_pairs.jsonl"
    p_fallback = out_dir / "fallback_queue.jsonl"
    p_blocked = out_dir / "blindness_blocked.jsonl"
    p_calib = out_dir / "calibration_audit.jsonl"

    # Resume state: load already completed Stage 1, accepted, fallback, and blocked keys
    stage1_cache: dict[str, dict[str, Any]] = {r["turn_key"]: r for r in _load_jsonl(p_stage1)}
    accepted_cache: dict[str, dict[str, Any]] = {r["turn_key"]: r for r in _load_jsonl(p_accepted)}
    fallback_keys: set[str] = {r["turn_key"] for r in _load_jsonl(p_fallback)}
    blocked_keys: set[str] = {r["turn_key"] for r in _load_jsonl(p_blocked)}
    calibrated_keys: set[str] = {r["turn_key"] for r in _load_jsonl(p_calib)}
    done_keys = (set(stage1_cache) | blocked_keys) if cfg.stage1_only else (set(accepted_cache) | fallback_keys | blocked_keys)

    # Preload running causal overrides from already-accepted turns (for clean resume)
    causal_overrides_by_session: dict[str, dict[int, str]] = {}
    for rec in accepted_cache.values():
        sid = str(rec.get("session_id") or "")
        if sid:
            causal_overrides_by_session.setdefault(sid, {})[int(rec["msg_index"])] = str(rec["final_think"])

    needed_lines = {int(item["session_line"]) for item in queue if item["turn_key"] not in done_keys}
    sessions = _load_sessions_by_line(input_jsonl, needed_lines)
    rng = random.Random(cfg.calibration_seed)
    calib_client = calibration_provider or teacher_provider

    # Fast asynchronous parallel Batch Stage 1 path (`--stage1-only --workers N`)
    # with AIMD adaptive throttling on concurrency timeouts/429s + automatic end-of-batch error recovery.
    if cfg.stage1_only:
        pending = [item for item in queue if str(item["turn_key"]) not in done_keys]
        write_lock = threading.Lock()
        t_start = time.monotonic()
        max_w = max(1, int(cfg.workers))
        controller = AdaptiveConcurrencyController(max_limit=max_w, min_limit=min(cfg.min_workers, max_w))

        # Wire AIMD throttle hook into providers that support it (e.g., OpenCodeCLIClient)
        prev_t_hook = getattr(teacher_provider, "on_throttle", None)
        prev_j_hook = getattr(judge_provider, "on_throttle", None)
        if hasattr(teacher_provider, "on_throttle"):
            setattr(teacher_provider, "on_throttle", controller.on_throttle)
        if hasattr(judge_provider, "on_throttle"):
            setattr(judge_provider, "on_throttle", controller.on_throttle)

        prog = {"ok": len(stage1_cache), "err": 0, "blocked": len(blocked_keys), "cost": 0.0, "total": len(queue)}
        failed_items: list[tuple[dict[str, Any], str]] = []

        def _log_progress(force: bool = False, tag: str = "Stage1") -> None:
            done_n = prog["ok"] + prog["err"] + prog["blocked"]
            if force or done_n % 10 == 0 or done_n == prog["total"]:
                elapsed = max(0.1, time.monotonic() - t_start)
                done_new = max(0, prog["ok"] - len(stage1_cache))
                rate = (done_new / elapsed) * 60.0
                rem = max(0, prog["total"] - prog["ok"] - prog["blocked"])
                eta_min = (rem / rate) if rate > 0 else 0.0
                print(
                    f"[{tag}] ok={prog['ok']}/{prog['total']} err={prog['err']} blocked={prog['blocked']} "
                    f"slots={controller.current_limit}/{max_w} throttles={controller.throttle_events} "
                    f"cost=${prog['cost']:.4f} rate={rate:.1f}/min eta={eta_min:.1f}m",
                    file=sys.stderr,
                    flush=True,
                )

        def _process_stage1_item(item: dict[str, Any], gate: AdaptiveConcurrencyController, tag: str = "Stage1") -> None:
            tkey = str(item["turn_key"])
            rec = sessions.get(int(item["session_line"]))
            if not rec:
                return
            sid = str(item["session_id"])
            m_idx = int(item["msg_index"])
            source_lang = str(item.get("source_lang") or "en")
            is_star = item.get("backfill_mode") == "star_action_grounded"
            blind_ctx = build_causal_turn_context(
                rec.get("messages") or [],
                m_idx,
                images_dir=cfg.images_dir,
                accepted_overrides=None,
                blind_sanitize=True,
                keep_results=cfg.keep_results,
                max_tool_result_chars=cfg.max_tool_result_chars,
                max_old_argument_chars=cfg.max_old_argument_chars,
                keep_images=cfg.keep_images,
                include_future_lookahead=(is_star and cfg.star_lookahead),
            )
            gate.acquire()
            try:
                s1 = _run_stage1_blind(
                    teacher_provider=teacher_provider,
                    judge_provider=judge_provider,
                    ctx_history=blind_ctx.history_text,
                    ctx_action=blind_ctx.action_text,
                    ctx_notes=blind_ctx.decision_notes,
                    ctx_task_prompt=blind_ctx.task_prompt_excerpt,
                    ctx_images=blind_ctx.image_paths,
                    source_lang=source_lang,
                    skip_style_norm=cfg.skip_stage1_style_norm,
                    star_backfill=is_star,
                    ctx_future_lookahead=blind_ctx.future_lookahead_text,
                    action_kind=blind_ctx.action_kind,
                )
            except BlindnessViolationError as exc:
                with write_lock:
                    _append_jsonl(p_blocked, {"turn_key": tkey, "session_id": sid, "msg_index": m_idx, "leaks": exc.leaks})
                    prog["blocked"] += 1
                    _log_progress(tag=tag)
                return
            except Exception as exc:
                err_str = str(exc)[:600]
                low = err_str.lower()
                if any(k in low for k in ("timeout", "timed out", "429", "rate", "502", "503", "504", "overloaded")):
                    gate.on_throttle("worker_exception")
                with write_lock:
                    failed_items.append((item, err_str))
                    prog["err"] += 1
                    _log_progress(tag=tag)
                return
            finally:
                gate.release()

            gate.on_success()
            s1_rec = {"turn_key": tkey, "session_id": sid, "msg_index": m_idx, **s1}
            with write_lock:
                _append_jsonl(p_stage1, s1_rec)
                prog["ok"] += 1
                prog["cost"] += float(s1.get("cost_usd") or 0.0)
                _log_progress(tag=tag)

        def _run_batch(items: list[dict[str, Any]], pool_workers: int, gate: AdaptiveConcurrencyController, tag: str) -> None:
            if pool_workers <= 1:
                for it in items:
                    _process_stage1_item(it, gate, tag)
            else:
                with ThreadPoolExecutor(max_workers=pool_workers) as pool:
                    futs = [pool.submit(_process_stage1_item, it, gate, tag) for it in items]
                    for fut in as_completed(futs):
                        fut.result()

        try:
            _run_batch(pending, max_w, controller, "Stage1")

            # Low-concurrency end-of-batch error recovery passes for any turns that timed out / failed under load
            for rpass in range(1, max(0, int(cfg.error_retry_passes)) + 1):
                if not failed_items:
                    break
                retry_batch = [it for it, _ in failed_items]
                failed_items = []
                prog["err"] = 0
                gentle_w = min(4, max_w)
                gentle_gate = AdaptiveConcurrencyController(max_limit=gentle_w, min_limit=1, cooldown_range=(4.0, 10.0))
                if hasattr(teacher_provider, "on_throttle"):
                    setattr(teacher_provider, "on_throttle", gentle_gate.on_throttle)
                if hasattr(judge_provider, "on_throttle"):
                    setattr(judge_provider, "on_throttle", gentle_gate.on_throttle)
                print(
                    f"[Stage1-RetryPass {rpass}] retrying {len(retry_batch)} failed/timed-out turns at workers={gentle_w}",
                    file=sys.stderr,
                    flush=True,
                )
                _run_batch(retry_batch, gentle_w, gentle_gate, f"Stage1-Retry{rpass}")
        finally:
            if hasattr(teacher_provider, "on_throttle"):
                setattr(teacher_provider, "on_throttle", prev_t_hook)
            if hasattr(judge_provider, "on_throttle"):
                setattr(judge_provider, "on_throttle", prev_j_hook)

        # Write only still-unresolved errors to stage1_errors.jsonl (clean overwrite so recovered turns don't linger)
        if failed_items:
            p_s1_err.write_text(
                "\n".join(
                    json.dumps(
                        {
                            "turn_key": str(it["turn_key"]),
                            "session_id": str(it["session_id"]),
                            "msg_index": int(it["msg_index"]),
                            "error": err,
                        },
                        ensure_ascii=False,
                    )
                    for it, err in failed_items
                )
                + "\n",
                encoding="utf-8",
            )
        elif p_s1_err.exists():
            p_s1_err.unlink()

        _log_progress(force=True)
        summary = summarize_out_dir(out_dir, queue_size=len(queue))
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        return summary

    # Process causally in (session_line, msg_index) order
    ordered = sorted(queue, key=lambda x: (int(x["session_line"]), int(x["msg_index"])))
    for item in ordered:
        tkey = str(item["turn_key"])
        if tkey in done_keys:
            continue
        rec = sessions.get(int(item["session_line"]))
        if not rec:
            continue

        sid = str(item["session_id"])
        m_idx = int(item["msg_index"])
        source_lang = str(item.get("source_lang") or "en")
        overrides = causal_overrides_by_session.setdefault(sid, {})

        # Build strictly blind causal context `[0 .. m_idx-1]` with running overrides
        is_star = item.get("backfill_mode") == "star_action_grounded"
        blind_ctx = build_causal_turn_context(
            rec.get("messages") or [],
            m_idx,
            images_dir=cfg.images_dir,
            accepted_overrides=overrides,
            blind_sanitize=True,
            keep_results=cfg.keep_results,
            max_tool_result_chars=cfg.max_tool_result_chars,
            max_old_argument_chars=cfg.max_old_argument_chars,
            keep_images=cfg.keep_images,
            include_future_lookahead=(is_star and cfg.star_lookahead),
        )

        # Escalation mode check: only skip Stage 1 on attempt 1 for simple routine text-only turns
        use_direct_escalation = (
            cfg.mode == "escalation"
            and item.get("tier") != "tier_a"
            and not blind_ctx.image_paths
            and item.get("bucket") == "routine"
        )

        # Stage 1 (Blind Teacher) — unless deferred by Escalation Hybrid
        s1: dict[str, Any] | None = stage1_cache.get(tkey)
        if s1 is None and not use_direct_escalation:
            try:
                s1 = _run_stage1_blind(
                    teacher_provider=teacher_provider,
                    judge_provider=judge_provider,
                    ctx_history=blind_ctx.history_text,
                    ctx_action=blind_ctx.action_text,
                    ctx_notes=blind_ctx.decision_notes,
                    ctx_task_prompt=blind_ctx.task_prompt_excerpt,
                    ctx_images=blind_ctx.image_paths,
                    source_lang=source_lang,
                    skip_style_norm=cfg.skip_stage1_style_norm,
                    star_backfill=is_star,
                    ctx_future_lookahead=blind_ctx.future_lookahead_text,
                    action_kind=blind_ctx.action_kind,
                )
            except BlindnessViolationError as exc:
                _append_jsonl(p_blocked, {"turn_key": tkey, "session_id": sid, "msg_index": m_idx, "leaks": exc.leaks})
                blocked_keys.add(tkey)
                done_keys.add(tkey)
                continue
            s1_rec = {"turn_key": tkey, "session_id": sid, "msg_index": m_idx, **s1}
            _append_jsonl(p_stage1, s1_rec)
            stage1_cache[tkey] = s1_rec

        if cfg.stage1_only:
            done_keys.add(tkey)
            continue

        # Stage 2 -> Stage 3A -> Stage 3B autonomous retry loop
        retry_feedback: str | None = None
        prev_attempt: str | None = None
        rejected_attempts: list[dict[str, Any]] = []
        accepted_record: dict[str, Any] | None = None

        for attempt in range(1, cfg.max_retries + 1):
            # If escalation failed attempt 1, escalate to full blind Stage 1 before attempt 2!
            if s1 is None and attempt > 1:
                try:
                    s1 = _run_stage1_blind(
                        teacher_provider=teacher_provider,
                        judge_provider=judge_provider,
                        ctx_history=blind_ctx.history_text,
                        ctx_action=blind_ctx.action_text,
                        ctx_notes=blind_ctx.decision_notes,
                        ctx_task_prompt=blind_ctx.task_prompt_excerpt,
                        ctx_images=blind_ctx.image_paths,
                        source_lang=source_lang,
                        skip_style_norm=cfg.skip_stage1_style_norm,
                        star_backfill=(item.get("backfill_mode") == "star_action_grounded"),
                        action_kind=blind_ctx.action_kind,
                    )
                except BlindnessViolationError as exc:
                    _append_jsonl(p_blocked, {"turn_key": tkey, "session_id": sid, "msg_index": m_idx, "leaks": exc.leaks})
                    blocked_keys.add(tkey)
                    break
                s1_rec = {"turn_key": tkey, "session_id": sid, "msg_index": m_idx, **s1}
                _append_jsonl(p_stage1, s1_rec)
                stage1_cache[tkey] = s1_rec

            ref_reasoning = s1["reasoning"] if s1 is not None else blind_ctx.decision_notes
            ref_key_points = s1["key_points"] if s1 is not None else [blind_ctx.decision_notes]

            s2_sys, s2_usr = build_stage2_messages(
                history_text=blind_ctx.history_text,
                action_text=blind_ctx.action_text,
                stage1_reasoning=ref_reasoning,
                key_points=ref_key_points,
                source_lang=source_lang,
                retry_feedback=retry_feedback,
                previous_attempt=prev_attempt,
                has_images=bool(blind_ctx.image_paths),
                action_kind=blind_ctx.action_kind,
            )
            s2_resp = base_provider.generate(
                system_prompt=s2_sys,
                user_prompt=s2_usr,
                images=blind_ctx.image_paths,
                max_tokens=4096,
                temperature=cfg.base_temperature,
            )
            candidate = (s2_resp.text or s2_resp.reasoning or "").strip()

            # Context-aware non-EN / CJK self-review BEFORE Tier 1 + Judge
            candidate_reviewed, lang_review = _run_context_aware_language_review(
                judge_provider=judge_provider,
                task_prompt_excerpt=blind_ctx.task_prompt_excerpt,
                text_role="base_thinking",
                expected_lang=source_lang,
                text=candidate,
            )

            # Stage 3A: Tier 1 Deterministic Gate
            t1 = run_tier1_gates(candidate_reviewed, ref_reasoning, expected_lang=source_lang,
                                 action_kind=blind_ctx.action_kind)
            if not t1.passed:
                attempt_rec = {
                    "turn_key": tkey,
                    "session_id": sid,
                    "msg_index": m_idx,
                    "attempt": attempt,
                    "base_think": candidate_reviewed,
                    "tier1_ok": False,
                    "tier1_reasons": t1.reasons,
                    "tier1_metrics": t1.metrics,
                    "lang_review": lang_review,
                    "judge": None,
                }
                _append_jsonl(p_attempts, attempt_rec)
                rejected_attempts.append(attempt_rec)
                retry_feedback = "Deterministic gate failed: " + "; ".join(t1.reasons)
                prev_attempt = candidate_reviewed
                continue

            # Stage 3B: Multimodal Judge (`claude-haiku-5-5` / `deepseek-v4.1-flash`)
            judge_res, fb_lang_review = _run_stage3b_judge(
                judge_provider=judge_provider,
                ctx_history=blind_ctx.history_text,
                ctx_action=blind_ctx.action_text,
                ctx_task_prompt=blind_ctx.task_prompt_excerpt,
                ctx_images=blind_ctx.image_paths,
                stage1_reasoning=ref_reasoning,
                key_points=ref_key_points,
                candidate_think=candidate_reviewed,
                source_lang=source_lang,
                blind_calibration=False,
                star_backfill=(item.get("backfill_mode") == "star_action_grounded"),
            )
            attempt_rec = {
                "turn_key": tkey,
                "session_id": sid,
                "msg_index": m_idx,
                "attempt": attempt,
                "base_think": candidate_reviewed,
                "tier1_ok": True,
                "tier1_reasons": [],
                "tier1_metrics": t1.metrics,
                "lang_review": lang_review,
                "feedback_lang_review": fb_lang_review,
                "judge": judge_res,
            }
            _append_jsonl(p_attempts, attempt_rec)

            # Random Main Teacher Blind Spot-Check Calibration
            if cfg.calibration_rate > 0 and tkey not in calibrated_keys and rng.random() < cfg.calibration_rate:
                try:
                    calib_res, _ = _run_stage3b_judge(
                        judge_provider=calib_client,
                        ctx_history=blind_ctx.history_text,
                        ctx_action=blind_ctx.action_text,
                        ctx_task_prompt=blind_ctx.task_prompt_excerpt,
                        ctx_images=blind_ctx.image_paths,
                        stage1_reasoning=ref_reasoning,
                        key_points=ref_key_points,
                        candidate_think=candidate_reviewed,
                        source_lang=source_lang,
                        blind_calibration=True,
                    )
                    _append_jsonl(
                        p_calib,
                        {
                            "turn_key": tkey,
                            "attempt": attempt,
                            "judge_total": judge_res["total"],
                            "judge_passed": judge_res["passed"],
                            "judge_premise_coverage": judge_res["scores"]["premise_coverage"],
                            "teacher_total": calib_res["total"],
                            "teacher_passed": calib_res["passed"],
                            "teacher_premise_coverage": calib_res["scores"]["premise_coverage"],
                            "pass_agree": judge_res["passed"] == calib_res["passed"],
                            "premise_hard_gate_agree": (
                                (judge_res["scores"]["premise_coverage"] == 3)
                                == (calib_res["scores"]["premise_coverage"] == 3)
                            ),
                            "score_diff": abs(judge_res["total"] - calib_res["total"]),
                        },
                    )
                    calibrated_keys.add(tkey)
                except BlindnessViolationError:
                    pass

            if judge_res["passed"]:
                score = int(judge_res["total"])
                sft_weight = cfg.sft_weight_high if score >= 9 else cfg.sft_weight_mid
                accepted_record = {
                    "turn_key": tkey,
                    "session_id": sid,
                    "msg_index": m_idx,
                    "final_think": candidate_reviewed,
                    "score": score,
                    "scores": judge_res["scores"],
                    "sft_weight": sft_weight,
                    "attempts_used": attempt,
                    "source": "stage2_base_on_policy",
                    "used_stage1": s1 is not None,
                }
                _append_jsonl(p_accepted, accepted_record)
                accepted_cache[tkey] = accepted_record
                # Update running causal history for turn t+1!
                overrides[m_idx] = candidate_reviewed

                # Harvest on-policy DPO pair if we had at least one failed attempt and final is 9-10
                if score >= 9 and rejected_attempts:
                    worst = rejected_attempts[0]
                    _append_jsonl(
                        p_dpo,
                        {
                            "turn_key": tkey,
                            "session_id": sid,
                            "msg_index": m_idx,
                            "chosen": candidate_reviewed,
                            "chosen_score": score,
                            "rejected": worst["base_think"],
                            "rejected_score": (worst["judge"] or {}).get("total", 0),
                            "rejected_reasons": worst["tier1_reasons"]
                            or (worst["judge"] or {}).get("missing_points")
                            or [(worst["judge"] or {}).get("feedback", "")],
                        },
                    )
                break

            # Failed Stage 3B -> record rejected & build targeted retry feedback
            rejected_attempts.append(attempt_rec)
            fb_parts: list[str] = []
            if judge_res["missing_points"]:
                fb_parts.append("Missing required points: " + "; ".join(judge_res["missing_points"]))
            if judge_res["invented_premise"]:
                fb_parts.append("Invented a premise not in the foundation; stay strictly on the foundation.")
            if judge_res["hindsight_leak"]:
                fb_parts.append("Hindsight leak detected; reason strictly from history up to this step.")
            if judge_res["action_mismatch"]:
                fb_parts.append("Reasoning does not cleanly conclude at the exact next action.")
            if judge_res["feedback"]:
                fb_parts.append(judge_res["feedback"])
            retry_feedback = "\n".join(fb_parts) or "Score below threshold; improve coverage and clarity."
            prev_attempt = candidate_reviewed

        if accepted_record is None and tkey not in blocked_keys:
            _append_jsonl(
                p_fallback,
                {
                    "turn_key": tkey,
                    "session_id": sid,
                    "msg_index": m_idx,
                    "attempts_exhausted": cfg.max_retries,
                    "fallback_think": s1["reasoning"] if s1 is not None else "",
                    "last_feedback": retry_feedback or "",
                },
            )
            fallback_keys.add(tkey)
        done_keys.add(tkey)

    summary = summarize_out_dir(out_dir, queue_size=len(queue))
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def summarize_out_dir(out_dir: Path, queue_size: int | None = None) -> dict[str, Any]:
    """Compute live metrics across all JSONL artifacts in `out_dir`."""
    queue = _load_jsonl(out_dir / "queue.jsonl")
    total_q = queue_size if queue_size is not None else len(queue)
    stage1_rows = _load_jsonl(out_dir / "stage1.jsonl")
    stage1_errs = _load_jsonl(out_dir / "stage1_errors.jsonl")
    accepted = _load_jsonl(out_dir / "accepted.jsonl")
    attempts = _load_jsonl(out_dir / "stage2_attempts.jsonl")
    dpo = _load_jsonl(out_dir / "dpo_pairs.jsonl")
    fallback = _load_jsonl(out_dir / "fallback_queue.jsonl")
    blocked = _load_jsonl(out_dir / "blindness_blocked.jsonl")
    calib = _load_jsonl(out_dir / "calibration_audit.jsonl")

    stage1_modes = Counter(str(r.get("stage1_mode") or "blind_roleplay") for r in stage1_rows)
    ha_audited = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict))
    ha_leaked = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict) and r["hindsight_audit"].get("hindsight_leak"))
    ha_calib = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict) and r["hindsight_audit"].get("calibration_fail"))
    ha_echo = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict) and r["hindsight_audit"].get("action_echo"))
    ha_unseen_before = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict) and r["hindsight_audit"].get("unseen_symbols_before"))
    ha_unseen_after = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict) and r["hindsight_audit"].get("unseen_symbols_after"))
    ha_revised = sum(1 for r in stage1_rows if isinstance(r.get("hindsight_audit"), dict) and r["hindsight_audit"].get("revised"))
    stage1_eff: dict[str, Any] = {"turns": len(stage1_rows)}
    if stage1_rows:
        out_toks = [int(r.get("output_tokens") or 0) for r in stage1_rows]
        in_toks = [int(r.get("input_tokens") or 0) for r in stage1_rows]
        rsn_toks = [int(r.get("reasoning_tokens") or 0) for r in stage1_rows]
        costs = [float(r.get("cost_usd") or 0.0) for r in stage1_rows]
        s1_chars = [int(r.get("stage1_reasoning_chars") or len(str(r.get("reasoning") or ""))) for r in stage1_rows]
        int_rc = [int(r.get("provider_internal_reasoning_chars") or 0) for r in stage1_rows]
        lats = [int(r.get("latency_ms") or 0) for r in stage1_rows]
        stage1_eff.update(
            {
                "total_input_tokens": sum(in_toks),
                "total_output_tokens": sum(out_toks),
                "total_reasoning_tokens": sum(rsn_toks),
                "total_cost_usd": round(sum(costs), 6),
                "avg_output_tokens": round(sum(out_toks) / len(stage1_rows), 1),
                "avg_reasoning_tokens": round(sum(rsn_toks) / len(stage1_rows), 1),
                "max_reasoning_tokens": max(rsn_toks),
                "max_output_tokens": max(out_toks),
                "avg_stage1_chars": round(sum(s1_chars) / len(stage1_rows), 1),
                "avg_provider_internal_reasoning_chars": round(sum(int_rc) / len(stage1_rows), 1),
                "avg_latency_ms": round(sum(lats) / len(stage1_rows), 1),
            }
        )

    processed = len(accepted) + len(fallback) + len(blocked)
    # A turn that waits for its next attempt was tried too: without it both rates read 1.0 until a turn runs out of attempts.
    tried = {str(r["turn_key"]) for rows in (attempts, accepted, fallback) for r in rows}
    pass_at_1 = sum(1 for r in accepted if int(r.get("attempts_used", 0)) == 1)
    score_hist = Counter(int(r.get("score", 0)) for r in accepted)
    gate_fail_reasons = Counter()
    lang_reviews_total = 0
    lang_reviews_intentional = 0
    lang_reviews_revised = 0
    for a in attempts:
        for reason in a.get("tier1_reasons") or []:
            gate_fail_reasons[reason.split(" ")[0]] += 1
        for lr_key in ("lang_review", "feedback_lang_review"):
            lr = a.get(lr_key)
            if isinstance(lr, dict):
                lang_reviews_total += 1
                if lr.get("intentional"):
                    lang_reviews_intentional += 1
                if lr.get("changed"):
                    lang_reviews_revised += 1

    calib_summary: dict[str, Any] = {"audited": len(calib)}
    if calib:
        calib_summary["pass_agreement_rate"] = round(sum(1 for c in calib if c.get("pass_agree")) / len(calib), 4)
        calib_summary["premise_hard_gate_agreement_rate"] = round(
            sum(1 for c in calib if c.get("premise_hard_gate_agree")) / len(calib), 4
        )
        calib_summary["mean_abs_score_diff"] = round(sum(float(c.get("score_diff", 0)) for c in calib) / len(calib), 3)

    return {
        "queue_total": total_q,
        "processed": processed,
        "accepted": len(accepted),
        "fallback": len(fallback),
        "blindness_blocked": len(blocked),
        "stage1_completed": len(stage1_rows),
        "stage1_errors": len(stage1_errs),
        "stage1_modes": dict(stage1_modes),
        "stage1_hindsight_audit": {
            "audited": ha_audited,
            "leaks_caught": ha_leaked,
            "calibration_fails": ha_calib,
            "action_echos": ha_echo,
            "unseen_symbol_flags_before": ha_unseen_before,
            "unseen_symbol_flags_after": ha_unseen_after,
            "leaks_revised": ha_revised,
        },
        "stage1_token_efficiency": stage1_eff,
        "turns_tried": len(tried),
        "in_retry_queue": len(tried - {str(r["turn_key"]) for rows in (accepted, fallback) for r in rows}),
        "pass_at_1_rate": round(pass_at_1 / len(tried), 4) if tried else 0.0,
        "pass_at_3_rate": round(len(accepted) / len(tried), 4) if tried else 0.0,
        "score_histogram": dict(sorted(score_hist.items())),
        "dpo_pairs": len(dpo),
        "total_stage2_attempts": len(attempts),
        "tier1_fail_counts": dict(gate_fail_reasons.most_common(15)),
        "language_self_reviews": {
            "total_flagged": lang_reviews_total,
            "preserved_intentional": lang_reviews_intentional,
            "revised_leaks": lang_reviews_revised,
        },
        "teacher_calibration": calib_summary,
    }


# The names that Stage 1 and Stage 2 saw in place of real ones, without the plain words and phrases among them. A rewrite
# that uses one of them where the real session has none speaks of a path or a file that the call taught with it does not use.
SANITISED_NAMES = tuple(sorted({
    r.replace("<WORKSPACE>/", "") for _, r in SANITIZE_RULES
    if isinstance(r, str) and r and " " not in r and re.search(r"[/._-]|[a-z][A-Z]", r)
}))


def apply_accepted_rewrites(
    *,
    input_jsonl: Path,
    accepted_jsonl: Path | list[Path],
    output_jsonl: Path,
    fallback_jsonl: Path | None = None,
    include_fallbacks: bool = False,
) -> dict[str, int]:
    """Write accepted rewritten `<think>` blocks back onto normalized sessions before 03.

    Supports BOTH `v5` guided rewrites (non-empty original `reasoning_content`) AND `v5.1`
    STaR action-grounded backfills (empty original `reasoning_content`). Accepts one or
    multiple `accepted.jsonl` files.
    """
    acc_paths = [accepted_jsonl] if isinstance(accepted_jsonl, Path) else list(accepted_jsonl)
    rewrites: dict[str, dict[str, Any]] = {}
    for ap in acc_paths:
        for r in _load_jsonl(ap):
            rewrites[str(r["turn_key"])] = {
                "think": str(r["final_think"]),
                "score": int(r.get("score", 10)),
                "sft_weight": float(r.get("sft_weight", 1.0)),
                "source": str(r.get("source") or "stage2_base_on_policy"),
            }
    if include_fallbacks and fallback_jsonl and fallback_jsonl.exists():
        for r in _load_jsonl(fallback_jsonl):
            tkey = str(r["turn_key"])
            fb = str(r.get("fallback_think") or "").strip()
            if tkey not in rewrites and fb:
                rewrites[tkey] = {"think": fb, "score": 7, "sft_weight": 0.5, "source": "stage1_fallback"}

    stats = {
        "sessions_total": 0, "sessions_modified": 0, "turns_replaced": 0, "turns_backfilled": 0,
        "rewrites_naming_sanitised_names": 0, "legacy_matches": 0,
    }
    matched: Counter[str] = Counter()
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with input_jsonl.open("r", encoding="utf-8", errors="replace") as fin, output_jsonl.open("w", encoding="utf-8") as fout:
        for line in fin:
            raw = line.strip()
            if not raw:
                continue
            stats["sessions_total"] += 1
            rec = json.loads(raw)
            msgs = rec.get("messages") or []
            sid = compute_session_id(msgs)
            legacy_sid = compute_legacy_session_id(msgs)
            changed = False
            real_text = json.dumps(msgs, ensure_ascii=False)
            new_msgs = []
            for m_idx, m in enumerate(msgs):
                if isinstance(m, dict) and m.get("role") == "assistant":
                    orig_rc = str(m.get("reasoning_content") or "").strip()
                    tkey = make_turn_key(sid, m_idx, orig_rc)
                    legacy_tkey = make_turn_key(legacy_sid, m_idx, orig_rc)
                    used_key = tkey if tkey in rewrites else (legacy_tkey if legacy_tkey in rewrites else None)
                    rw = rewrites.get(used_key) if used_key is not None else None
                    if used_key is not None and rw is not None:
                        matched[used_key] += 1
                        if used_key == legacy_tkey and legacy_tkey != tkey:
                            stats["legacy_matches"] += 1
                    if rw is not None and any(n in rw["think"] and n not in real_text for n in SANITISED_NAMES):
                        stats["rewrites_naming_sanitised_names"] += 1  # the turn keeps the thinking it had
                    elif rw is not None:
                        m = {
                            **m,
                            "reasoning_content": rw["think"],
                            "v5_score": rw["score"],
                            "v5_sft_weight": rw["sft_weight"],
                            "v5_source": rw["source"],
                        }
                        stats["turns_replaced"] += 1
                        if not orig_rc:
                            stats["turns_backfilled"] += 1
                        changed = True
                new_msgs.append(m)
            if changed:
                stats["sessions_modified"] += 1
                rec = {**rec, "messages": new_msgs}
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
    stats["rewrites_unapplied"] = sum(1 for k in rewrites if not matched[k])
    stats["rewrites_applied_twice"] = sum(1 for n in matched.values() if n > 1)
    return stats


def export_stage2_batch(
    *,
    input_jsonl: Path,
    queue_jsonl: Path,
    stage1_jsonl: Path,
    output_jsonl: Path,
    images_dir: Path | None = None,
    images_manifest_path: Path | None = None,
    keep_results: int = 3,
    max_tool_result_chars: int = 3000,
    max_old_argument_chars: int = 400,
    keep_images: int = 6,
) -> dict[str, Any]:
    """Export a clean, sanitized, self-contained Stage 2 batch file for remote Colab A100 execution.

    Zero raw unredacted session logs and zero API keys are included. Every prompt is
    pre-built from sanitized causal history + `stage1_reasoning` + `key_points[]`, and
    referenced image basenames are written to `images_manifest_path` for upload.
    """
    queue = _load_jsonl(queue_jsonl)
    s1_by_key = {str(r["turn_key"]): r for r in _load_jsonl(stage1_jsonl)}
    needed_lines = {int(it["session_line"]) for it in queue if str(it["turn_key"]) in s1_by_key}
    sessions = _load_sessions_by_line(input_jsonl, needed_lines)

    exported = 0
    referenced_images: set[str] = set()
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as fout:
        for item in sorted(queue, key=lambda x: (int(x["session_line"]), int(x["msg_index"]))):
            tkey = str(item["turn_key"])
            s1 = s1_by_key.get(tkey)
            if s1 is None:
                continue
            rec = sessions.get(int(item["session_line"]))
            if not rec:
                continue
            m_idx = int(item["msg_index"])
            source_lang = str(item.get("source_lang") or "en")
            ctx = build_causal_turn_context(
                rec.get("messages") or [],
                m_idx,
                images_dir=images_dir,
                blind_sanitize=True,
                keep_results=keep_results,
                max_tool_result_chars=max_tool_result_chars,
                max_old_argument_chars=max_old_argument_chars,
                keep_images=keep_images,
            )
            img_names = [p.name for p in ctx.image_paths]
            referenced_images.update(img_names)
            s2_sys, s2_usr = build_stage2_messages(
                history_text=ctx.history_text,
                action_text=ctx.action_text,
                stage1_reasoning=str(s1["reasoning"]),
                key_points=list(s1["key_points"]),
                source_lang=source_lang,
                has_images=bool(img_names),
                action_kind=ctx.action_kind,
            )
            fout.write(
                json.dumps(
                    {
                        "turn_key": tkey,
                        "session_id": str(item["session_id"]),
                        "msg_index": m_idx,
                        "source_lang": source_lang,
                        "backfill_mode": str(item.get("backfill_mode") or "guided_notes"),
                        "source_batch": str(item.get("source_batch") or "v5_guided"),
                        "system_prompt": s2_sys,
                        "user_prompt": s2_usr,
                        "images": img_names,
                        "stage1_chars": len(str(s1["reasoning"])),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            exported += 1

    if images_manifest_path is not None:
        images_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        images_manifest_path.write_text(
            "\n".join(sorted(referenced_images)) + ("\n" if referenced_images else ""),
            encoding="utf-8",
        )

    return {
        "exported_turns": exported,
        "unique_images": len(referenced_images),
        "output_jsonl": str(output_jsonl),
        "images_manifest": str(images_manifest_path) if images_manifest_path else None,
    }


def merge_stage2_batches(
    *,
    batch_inputs: list[Path],
    output_jsonl: Path,
    images_manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Merge multiple exported Stage 2 batch JSONLs (e.g., v5 + v5.1) into one Colab A100 upload."""
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    imgs: set[str] = set()
    by_batch: Counter[str] = Counter()

    for bp in batch_inputs:
        for r in _load_jsonl(bp):
            tk = str(r["turn_key"])
            if tk in seen:
                continue
            seen.add(tk)
            rows.append(r)
            by_batch[str(r.get("source_batch") or "v5_guided")] += 1
            for im in r.get("images") or []:
                imgs.add(str(im))

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as fout:
        for r in rows:
            fout.write(json.dumps(r, ensure_ascii=False) + "\n")

    if images_manifest_path is not None:
        images_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        images_manifest_path.write_text("\n".join(sorted(imgs)) + ("\n" if imgs else ""), encoding="utf-8")

    return {
        "merged_turns": len(rows),
        "by_source_batch": dict(by_batch),
        "unique_images": len(imgs),
        "output_jsonl": str(output_jsonl),
        "images_manifest": str(images_manifest_path) if images_manifest_path else None,
    }


def clean_stage1_residual_leaks(
    *,
    input_jsonl: Path,
    queue_jsonl: Path,
    stage1_jsonl: Path,
    judge_provider: LLMProvider,
    workers: int = 8,
    max_passes: int = 2,
) -> dict[str, Any]:
    """Run targeted Context-Aware Language Self-Review on any Stage 1 turns with residual unexpected scripts.

    Creates a `.bak` backup of `stage1_jsonl` before overwriting with cleaned records.
    """
    queue = {str(r["turn_key"]): r for r in _load_jsonl(queue_jsonl)}
    rows = _load_jsonl(stage1_jsonl)
    if not rows:
        return {"total": 0, "flagged_before": 0, "revised": 0, "preserved_intentional": 0, "remaining_leaks": 0}

    # Identify turns that still have non-intentional unexpected scripts
    target_indices: list[int] = []
    needed_lines: set[int] = set()
    for i, r in enumerate(rows):
        tkey = str(r["turn_key"])
        qi = queue.get(tkey)
        if not qi:
            continue
        lr = r.get("stage1_lang_review")
        if isinstance(lr, dict) and lr.get("intentional"):
            continue
        det = detect_unexpected_scripts(str(r.get("reasoning") or ""), expected_lang=str(qi.get("source_lang") or "en"))
        if det.flagged:
            target_indices.append(i)
            needed_lines.add(int(qi["session_line"]))

    if not target_indices:
        return {"total": len(rows), "flagged_before": 0, "revised": 0, "preserved_intentional": 0, "remaining_leaks": 0}

    sessions = _load_sessions_by_line(input_jsonl, needed_lines)
    lock = threading.Lock()
    stats = {"total": len(rows), "flagged_before": len(target_indices), "revised": 0, "preserved_intentional": 0, "errors": 0}

    def _clean_one(idx: int) -> None:
        r = rows[idx]
        qi = queue[str(r["turn_key"])]
        lang = str(qi.get("source_lang") or "en")
        rec = sessions.get(int(qi["session_line"])) or {}
        msgs = rec.get("messages") or []
        first_u = next((str(m.get("content") or "") for m in msgs if m.get("role") == "user" and str(m.get("content") or "").strip()), "")
        text = str(r.get("reasoning") or "")
        last_lr: dict[str, Any] | None = None
        for _ in range(max_passes):
            det = detect_unexpected_scripts(text, expected_lang=lang)
            if not det.flagged:
                break
            try:
                new_text, lr = _run_context_aware_language_review(
                    judge_provider=judge_provider,
                    task_prompt_excerpt=first_u[:2000],
                    text_role="stage1_reasoning_cleanup",
                    expected_lang=lang,
                    text=text,
                )
            except Exception:
                with lock:
                    stats["errors"] += 1
                return
            last_lr = lr
            if lr and lr.get("intentional"):
                break
            text = new_text

        with lock:
            if last_lr and last_lr.get("intentional"):
                r["stage1_lang_review"] = last_lr
                stats["preserved_intentional"] += 1
            elif text != str(r.get("reasoning") or ""):
                r["reasoning"] = text
                r["stage1_reasoning_chars"] = len(text)
                r["stage1_lang_review"] = last_lr
                stats["revised"] += 1

    max_w = max(1, min(int(workers), len(target_indices)))
    if max_w == 1:
        for i in target_indices:
            _clean_one(i)
    else:
        with ThreadPoolExecutor(max_workers=max_w) as pool:
            futs = [pool.submit(_clean_one, i) for i in target_indices]
            for f in as_completed(futs):
                f.result()

    # Count remaining non-intentional script hits after cleanup
    remaining = 0
    for i in target_indices:
        r = rows[i]
        qi = queue[str(r["turn_key"])]
        lr = r.get("stage1_lang_review")
        if isinstance(lr, dict) and lr.get("intentional"):
            continue
        if detect_unexpected_scripts(str(r.get("reasoning") or ""), expected_lang=str(qi.get("source_lang") or "en")).flagged:
            remaining += 1
    stats["remaining_leaks"] = remaining

    bak = stage1_jsonl.with_suffix(".jsonl.bak")
    bak.write_text(stage1_jsonl.read_text(encoding="utf-8"), encoding="utf-8")
    stage1_jsonl.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return stats


def _really_rejected(attempt: dict[str, Any]) -> bool:
    """A failed attempt that is bad thinking: the judge gave it less than 7, or a gate found a defect in the text itself.

    A draft that only copied the Stage 1 text, was shorter than the floor or was cut at the token limit is no such example.
    """
    if attempt.get("judge") is not None:
        return int(attempt["judge"].get("total", 10)) < 7
    not_defects = ("verbatim_copy", "too_short", "cut_at_token_cap")
    return any(r.split(" ")[0] not in not_defects for r in attempt.get("tier1_reasons") or [])


def verify_stage2_batch(
    *,
    input_jsonl: Path,
    out_dir: Path,
    stage2_outputs_jsonl: Path,
    judge_provider: LLMProvider,
    queue_jsonl: Path | None = None,
    stage1_jsonl: Path | None = None,
    config: PipelineConfig | None = None,
) -> dict[str, Any]:
    """Async parallel Stage 3 verifier for Stage 2 outputs produced on Colab A100.

    Runs on PC (`GPU 0%`) across `--workers N` parallel threads with AIMD throttling:
    1. Context-Aware Non-EN/CJK Self-Review on `base_think`.
    2. Stage 3A Tier 1 Deterministic Gate (0 ms — catches any `Qwen4 v4` loop / code block).
    3. Stage 3B Multimodal Judge (`deepseek-v4.1-flash` 0–10 + real images + feedback review).
    4. Appends passing turns to `accepted.jsonl`, harvests `(chosen 9–10, rejected <7)` DPO
       pairs in `dpo_pairs.jsonl`, exports failed turns with attempt < `max_retries` into
       `stage2_retry_batch_input.jsonl` (pre-baked with exact feedback), and sends exhausted
       turns to `fallback_queue.jsonl`.
    """
    cfg = config or PipelineConfig()
    out_dir.mkdir(parents=True, exist_ok=True)
    q_path = queue_jsonl or (out_dir / "queue.jsonl")
    s1_path = stage1_jsonl or (out_dir / "stage1.jsonl")

    p_attempts = out_dir / "stage2_attempts.jsonl"
    p_accepted = out_dir / "accepted.jsonl"
    p_dpo = out_dir / "dpo_pairs.jsonl"
    p_fallback = out_dir / "fallback_queue.jsonl"
    p_retry_batch = out_dir / "stage2_retry_batch_input.jsonl"
    p_retry_imgs = out_dir / "stage2_retry_images_manifest.txt"

    queue_by_key = {str(r["turn_key"]): r for r in _load_jsonl(q_path)}
    s1_by_key = {str(r["turn_key"]): r for r in _load_jsonl(s1_path)}
    accepted_keys = {str(r["turn_key"]) for r in _load_jsonl(p_accepted)}
    fallback_keys = {str(r["turn_key"]) for r in _load_jsonl(p_fallback)}
    dpo_keys = {str(r["turn_key"]) for r in _load_jsonl(p_dpo)}

    # Load historical attempts so retry rounds can pair with earlier rejected drafts for DPO
    prior_attempts_by_key: dict[str, list[dict[str, Any]]] = {}
    seen_attempt_pairs: set[tuple[str, int]] = set()
    for a in _load_jsonl(p_attempts):
        tk = str(a["turn_key"])
        att = int(a.get("attempt", 1))
        prior_attempts_by_key.setdefault(tk, []).append(a)
        seen_attempt_pairs.add((tk, att))

    s2_rows = _load_jsonl(stage2_outputs_jsonl)
    pending: list[dict[str, Any]] = []
    not_in_queue = 0
    for row in s2_rows:
        tk = str(row["turn_key"])
        att = int(row.get("attempt", 1))
        if tk not in queue_by_key or tk not in s1_by_key:
            not_in_queue += 1  # a file of several sources is verified once for each folder, so some are expected
        elif tk not in accepted_keys and tk not in fallback_keys and (tk, att) not in seen_attempt_pairs:
            seen_attempt_pairs.add((tk, att))  # a resumed Stage 2 run may have written the same output twice
            pending.append(row)
    if s2_rows and not_in_queue == len(s2_rows):
        raise ValueError(f"none of the {len(s2_rows)} outputs in {stage2_outputs_jsonl} has a queue and a Stage 1 row in {out_dir}")

    needed_lines = {int(queue_by_key[str(r["turn_key"])]["session_line"]) for r in pending}
    sessions = _load_sessions_by_line(input_jsonl, needed_lines)

    write_lock = threading.Lock()
    max_w = max(1, int(cfg.workers))
    controller = AdaptiveConcurrencyController(max_limit=max_w, min_limit=min(cfg.min_workers, max_w))
    prev_j_hook = getattr(judge_provider, "on_throttle", None)
    if hasattr(judge_provider, "on_throttle"):
        setattr(judge_provider, "on_throttle", controller.on_throttle)

    t_start = time.monotonic()
    prog = {"done": 0, "accepted": 0, "retry": 0, "fallback": 0, "err": 0, "total": len(pending)}

    def _log_prog(force: bool = False) -> None:
        if force or prog["done"] % 10 == 0 or prog["done"] == prog["total"]:
            elapsed = max(0.1, time.monotonic() - t_start)
            rate = (prog["done"] / elapsed) * 60.0
            print(
                f"[Stage3] {prog['done']}/{prog['total']} acc={prog['accepted']} retry={prog['retry']} "
                f"fb={prog['fallback']} err={prog['err']} slots={controller.current_limit}/{max_w} rate={rate:.1f}/min",
                file=sys.stderr,
                flush=True,
            )

    def _verify_one(row: dict[str, Any]) -> None:
        tk = str(row["turn_key"])
        att = int(row.get("attempt", 1))
        candidate = str(row.get("base_think") or "").strip()
        item = queue_by_key[tk]
        s1 = s1_by_key[tk]
        rec = sessions.get(int(item["session_line"]))
        if not rec:
            return
        sid = str(item["session_id"])
        m_idx = int(item["msg_index"])
        source_lang = str(item.get("source_lang") or "en")
        ref_reasoning = str(s1["reasoning"])
        ref_kps = list(s1["key_points"])

        ctx = build_causal_turn_context(
            rec.get("messages") or [],
            m_idx,
            images_dir=cfg.images_dir,
            blind_sanitize=True,
            keep_results=cfg.keep_results,
            max_tool_result_chars=cfg.max_tool_result_chars,
            max_old_argument_chars=cfg.max_old_argument_chars,
            keep_images=cfg.keep_images,
        )

        controller.acquire()
        try:
            cand_reviewed, lang_review = _run_context_aware_language_review(
                judge_provider=judge_provider,
                task_prompt_excerpt=ctx.task_prompt_excerpt,
                text_role="base_thinking",
                expected_lang=source_lang,
                text=candidate,
            )
            t1 = run_tier1_gates(cand_reviewed, ref_reasoning, expected_lang=source_lang,
                                 finish_reason=str(row.get("finish_reason") or ""), action_kind=ctx.action_kind)
            if not t1.passed:
                attempt_rec = {
                    "turn_key": tk,
                    "session_id": sid,
                    "msg_index": m_idx,
                    "attempt": att,
                    "base_think": cand_reviewed,
                    "tier1_ok": False,
                    "tier1_reasons": t1.reasons,
                    "tier1_metrics": t1.metrics,
                    "lang_review": lang_review,
                    "judge": None,
                }
                fb = "Deterministic gate failed: " + "; ".join(t1.reasons)
                passed = False
                judge_res = None
            else:
                judge_res, fb_lang_review = _run_stage3b_judge(
                    judge_provider=judge_provider,
                    ctx_history=ctx.history_text,
                    ctx_action=ctx.action_text,
                    ctx_task_prompt=ctx.task_prompt_excerpt,
                    ctx_images=ctx.image_paths,
                    stage1_reasoning=ref_reasoning,
                    key_points=ref_kps,
                    candidate_think=cand_reviewed,
                    source_lang=source_lang,
                    blind_calibration=False,
                    star_backfill=(item.get("backfill_mode") == "star_action_grounded"),
                )
                attempt_rec = {
                    "turn_key": tk,
                    "session_id": sid,
                    "msg_index": m_idx,
                    "attempt": att,
                    "base_think": cand_reviewed,
                    "tier1_ok": True,
                    "tier1_reasons": [],
                    "tier1_metrics": t1.metrics,
                    "lang_review": lang_review,
                    "feedback_lang_review": fb_lang_review,
                    "judge": judge_res,
                }
                passed = bool(judge_res["passed"])
                fb_parts: list[str] = []
                if judge_res["missing_points"]:
                    fb_parts.append("Missing required points: " + "; ".join(judge_res["missing_points"]))
                if judge_res["invented_premise"]:
                    fb_parts.append("Invented a premise not in the foundation; stay strictly on the foundation.")
                if judge_res["hindsight_leak"]:
                    fb_parts.append("Hindsight leak detected; reason strictly from history up to this step.")
                if judge_res["action_mismatch"]:
                    fb_parts.append("Reasoning does not cleanly conclude at the exact next action.")
                if judge_res["feedback"]:
                    fb_parts.append(judge_res["feedback"])
                fb = "\n".join(fb_parts) or "Score below threshold; improve coverage and clarity."
        except Exception as exc:
            err_s = str(exc).lower()
            if any(k in err_s for k in ("timeout", "timed out", "429", "rate", "502", "503", "504", "overloaded")):
                controller.on_throttle("stage3_exception")
            with write_lock:
                _append_jsonl(out_dir / "stage3_errors.jsonl", {"turn_key": tk, "attempt": att, "error": repr(exc)[:400]})
                prog["err"] += 1
                prog["done"] += 1
                _log_prog()
            return
        finally:
            controller.release()

        controller.on_success()
        with write_lock:
            prior_list = prior_attempts_by_key.setdefault(tk, [])
            if passed and judge_res is not None:
                score = int(judge_res["total"])
                sft_weight = cfg.sft_weight_high if score >= 9 else cfg.sft_weight_mid
                _append_jsonl(
                    p_accepted,
                    {
                        "turn_key": tk,
                        "session_id": sid,
                        "msg_index": m_idx,
                        "final_think": cand_reviewed,
                        "score": score,
                        "scores": judge_res["scores"],
                        "sft_weight": sft_weight,
                        "attempts_used": att,
                        "source": "stage2_qwen4_batch",
                        "used_stage1": True,
                    },
                )
                accepted_keys.add(tk)
                # Harvest on-policy DPO pair if an earlier attempt failed and this retry hit 9–10!
                negatives = [a for a in prior_list if _really_rejected(a)]
                if score >= 9 and negatives and tk not in dpo_keys:
                    worst = negatives[0]
                    _append_jsonl(
                        p_dpo,
                        {
                            "turn_key": tk,
                            "session_id": sid,
                            "msg_index": m_idx,
                            "chosen": cand_reviewed,
                            "chosen_score": score,
                            "rejected": worst["base_think"],
                            "rejected_score": (worst.get("judge") or {}).get("total", 0),
                            "rejected_reasons": worst.get("tier1_reasons")
                            or (worst.get("judge") or {}).get("missing_points")
                            or [(worst.get("judge") or {}).get("feedback", "")],
                        },
                    )
                    dpo_keys.add(tk)
                prog["accepted"] += 1
            else:
                prior_list.append(attempt_rec)
                if att >= cfg.max_retries:
                    _append_jsonl(
                        p_fallback,
                        {
                            "turn_key": tk,
                            "session_id": sid,
                            "msg_index": m_idx,
                            "attempts_exhausted": att,
                            "fallback_think": ref_reasoning,
                            "last_feedback": fb,
                        },
                    )
                    fallback_keys.add(tk)
                    prog["fallback"] += 1
                else:
                    img_names = [p.name for p in ctx.image_paths]
                    s2_sys, s2_usr = build_stage2_messages(
                        history_text=ctx.history_text,
                        action_text=ctx.action_text,
                        stage1_reasoning=ref_reasoning,
                        key_points=ref_kps,
                        source_lang=source_lang,
                        retry_feedback=fb,
                        previous_attempt=cand_reviewed,
                        has_images=bool(img_names),
                        action_kind=ctx.action_kind,
                    )
                    _append_jsonl(  # at once, not at the end of the pass: an interrupted pass must not lose it
                        p_retry_batch,
                        {
                            "turn_key": tk,
                            "session_id": sid,
                            "msg_index": m_idx,
                            "attempt": att + 1,
                            "source_lang": source_lang,
                            "backfill_mode": str(item.get("backfill_mode") or "guided_notes"),
                            "source_batch": str(item.get("source_batch") or "v5_guided"),
                            "system_prompt": s2_sys,
                            "user_prompt": s2_usr,
                            "images": img_names,
                            "stage1_chars": len(ref_reasoning),
                        }
                    )
                    prog["retry"] += 1
            # Last: this record is what marks the output as verified, so its verdict must be on disk before it.
            _append_jsonl(p_attempts, attempt_rec)
            prog["done"] += 1
            _log_prog()

    try:
        if max_w <= 1:
            for r in pending:
                _verify_one(r)
        else:
            with ThreadPoolExecutor(max_workers=max_w) as pool:
                futs = [pool.submit(_verify_one, r) for r in pending]
                for f in as_completed(futs):
                    f.result()
    finally:
        if hasattr(judge_provider, "on_throttle"):
            setattr(judge_provider, "on_throttle", prev_j_hook)
        # The file holds the records of the earlier round and those this pass appended. One stays for each turn that is
        # still open: its latest attempt. Also after an interrupted pass, so that no turn is generated at two attempts.
        merged_retry_by_key: dict[str, dict[str, Any]] = {}
        for r in _load_jsonl(p_retry_batch):
            rtk = str(r.get("turn_key") or "")
            if rtk and rtk not in accepted_keys and rtk not in fallback_keys:
                if int(r.get("attempt", 1)) >= int(merged_retry_by_key.get(rtk, r).get("attempt", 1)):
                    merged_retry_by_key[rtk] = r
        final_retry_records = sorted(merged_retry_by_key.values(), key=lambda x: (x["session_id"], x["msg_index"]))
        if final_retry_records:
            retry_images = sorted({str(im) for r in final_retry_records for im in r.get("images") or []})
            p_retry_batch.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in final_retry_records) + "\n", encoding="utf-8"
            )
            p_retry_imgs.write_text("\n".join(retry_images) + ("\n" if retry_images else ""), encoding="utf-8")
        elif p_retry_batch.exists():
            p_retry_batch.unlink()

    _log_prog(force=True)
    summary = summarize_out_dir(out_dir, queue_size=len(queue_by_key))
    summary["stage3_batch_run"] = {
        "verified": prog["done"],
        "accepted_this_pass": prog["accepted"],
        "queued_for_retry": len(final_retry_records),
        "retry_batch_file": str(p_retry_batch) if final_retry_records else None,
        "fallbacks_this_pass": prog["fallback"],
        "errors_this_pass": prog["err"],
        "outputs_not_in_queue": not_in_queue,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary
