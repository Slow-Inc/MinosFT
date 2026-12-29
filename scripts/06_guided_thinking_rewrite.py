#!/usr/bin/env python3
"""MinosFT v5 Autonomous Blind-Roleplay Guided Self-Distillation CLI.

Subcommands:
  extract            Build a deduplicated, train-safe work queue (`pilot30`, `tier_a`, or `all`).
  verify-blindness   Run Layer-2 sanitization + Layer-4 Blindness Firewall on 100% of queued turns (0 API calls).
  run                Run the autonomous resumable Stage 1 -> Stage 2 -> Stage 3A/3B -> Calibration pipeline.
  status             Print live metrics, gate counts, language self-review stats, and Teacher calibration agreement.
  apply              Write accepted `<think>` rewrites back onto normalized sessions before `03_filter_rebalance.py`.

See PRD: `docs/superpowers/specs/2026-12-27-v5-autonomous-guided-distillation-prd.md`
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.v5_distill.extractor import extract_queue
from scripts.v5_distill.pipeline import (
    PipelineConfig,
    apply_accepted_rewrites,
    clean_stage1_residual_leaks,
    export_stage2_batch,
    merge_stage2_batches,
    run_pipeline,
    summarize_out_dir,
    verify_blindness_on_queue,
    verify_stage2_batch,
)
from scripts.v5_distill.providers import (
    AnthropicAPIClient,
    ClaudeCLIBlindClient,
    LLMProvider,
    MockProvider,
    OpenAICompatClient,
    OpenCodeCLIClient,
    OpenCodeServeClient,
)


def _load_dotenv_files(paths: list[Path]) -> None:
    """Load KEY=VALUE pairs from local gitignored .env files into os.environ (without overwriting shell env)."""
    for path in paths:
        if not path.exists() or not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


def _read_key(api_key: str | None, api_key_env: str | None, api_key_file: str | None) -> str:
    if api_key:
        return api_key.strip()
    if api_key_file:
        return Path(api_key_file).read_text(encoding="utf-8").strip()
    if api_key_env:
        return os.environ.get(api_key_env, "").strip()
    return ""


def _build_mock_teacher() -> MockProvider:
    def _handle(call: dict[str, Any]) -> str:
        if "Candidate Internal Reasoning To Evaluate" in call["user_prompt"]:
            return json.dumps(
                {
                    "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
                    "total": 10,
                    "missing_points": [],
                    "invented_premise": False,
                    "hindsight_leak": False,
                    "action_mismatch": False,
                    "feedback": "",
                }
            )
        return json.dumps(
            {
                "reasoning": (
                    "I need to inspect the failing module first before editing because the recent tool output "
                    "points to an unexpected boundary condition in the parser. Checking the exact slice bounds "
                    "lets me keep the fix minimal and avoid breaking callers."
                ),
                "key_points": [
                    "Inspect the failing module before applying edits",
                    "Recent output indicates a boundary condition in the parser",
                    "Verify exact slice bounds to keep the fix minimal",
                ],
            }
        )

    return MockProvider("mock-teacher", _handle)


def _build_mock_base() -> MockProvider:
    def _handle(_call: dict[str, Any]) -> str:
        return (
            "Before modifying anything, I should inspect the failing module directly. "
            "The latest tool output points toward a boundary condition inside the parser, "
            "so checking the exact slice bounds first ensures a minimal patch that preserves existing caller behavior."
        )

    return MockProvider("mock-base", _handle)


def _build_mock_judge() -> MockProvider:
    def _handle(call: dict[str, Any]) -> str:
        if "Detected Unexpected Scripts" in call["user_prompt"]:
            return json.dumps({"intentional": True, "reason": "Mock review preserved text.", "revised_text": ""})
        return json.dumps(
            {
                "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
                "total": 10,
                "missing_points": [],
                "invented_premise": False,
                "hindsight_leak": False,
                "action_mismatch": False,
                "feedback": "",
            }
        )

    return MockProvider("mock-judge", _handle)


def _make_provider(
    *,
    role: str,
    backend: str,
    url: str | None,
    model: str,
    effort: str,
    api_key: str,
    timeout: int,
    claude_bin: str = "pure-claude",
    serve_pool: int = 4,
) -> LLMProvider:
    if backend == "mock":
        return {"teacher": _build_mock_teacher, "base": _build_mock_base, "judge": _build_mock_judge}[role]()
    if backend == "claude-cli":
        return ClaudeCLIBlindClient(model=model, effort=effort, claude_bin=claude_bin, timeout=timeout)
    if backend == "opencode-cli":
        return OpenCodeCLIClient(
            model=model,
            variant=effort if effort and effort != "default" else None,
            api_key=api_key,
            timeout=timeout,
        )
    if backend == "opencode-serve":
        return OpenCodeServeClient(
            model=model,
            variant=effort if effort and effort != "default" else None,
            api_key=api_key,
            timeout=timeout,
            pool_size=serve_pool,
        )
    if backend == "anthropic-api":
        if not api_key:
            raise SystemExit(f"{role}: anthropic-api backend requires an API key.")
        return AnthropicAPIClient(model=model, api_key=api_key, base_url=url or "https://api.anthropic.com", timeout=timeout)
    if backend == "openai-compat":
        if not url:
            raise SystemExit(f"{role}: openai-compat backend requires --{role}-url.")
        return OpenAICompatClient(base_url=url, model=model, api_key=api_key or "EMPTY", timeout=timeout)
    raise SystemExit(f"Unsupported backend {backend!r} for {role}.")


def cmd_extract(args: argparse.Namespace) -> int:
    queue, stats = extract_queue(
        input_jsonl=Path(args.input),
        scope=args.scope,
        v4_dir=Path(args.v4_dir) if args.v4_dir else None,
        train_only=not args.include_val,
        max_turns=args.max_turns,
        exclude_queues=[Path(p) for p in (args.exclude_queue or [])],
        exclude_benchmark=args.exclude_benchmark,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    q_path = out_dir / "queue.jsonl"
    with q_path.open("w", encoding="utf-8") as f:
        for item in queue:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    (out_dir / "extract_stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"queue_file": str(q_path), **stats}, indent=2, ensure_ascii=False))
    return 0


def cmd_verify_blindness(args: argparse.Namespace) -> int:
    q_path = Path(args.queue)
    queue = [json.loads(line) for line in q_path.read_text(encoding="utf-8").split("\n") if line.strip()]  # not splitlines: U+2028 is inside strings
    res = verify_blindness_on_queue(
        input_jsonl=Path(args.input),
        queue=queue,
        images_dir=Path(args.images_dir) if args.images_dir else None,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["blocked"] == 0 else 2


def cmd_run(args: argparse.Namespace) -> int:
    env_files = [ROOT / ".env", ROOT / ".env.local"]
    if args.env_file:
        env_files.append(Path(args.env_file))
    _load_dotenv_files(env_files)

    out_dir = Path(args.out_dir)
    q_path = Path(args.queue) if args.queue else out_dir / "queue.jsonl"
    if not q_path.exists():
        raise SystemExit(f"Queue file not found: {q_path}. Run `extract` first.")
    queue = [json.loads(line) for line in q_path.read_text(encoding="utf-8").split("\n") if line.strip()]
    if args.limit:
        queue = queue[: args.limit]

    teacher = _make_provider(
        role="teacher",
        backend=args.teacher_backend,
        url=args.teacher_url,
        model=args.teacher_model,
        effort=args.teacher_effort,
        api_key=_read_key(args.teacher_api_key, args.teacher_api_key_env, args.teacher_api_key_file),
        timeout=args.timeout,
        claude_bin=args.teacher_bin,
        serve_pool=args.serve_pool,
    )
    base = _make_provider(
        role="base",
        backend=args.base_backend,
        url=args.base_url,
        model=args.base_model,
        effort="high",
        api_key=_read_key(args.base_api_key, args.base_api_key_env, args.base_api_key_file),
        timeout=args.timeout,
    )
    # Share the single opencode-serve process when teacher and judge use the exact same serve model & key
    if (
        args.judge_backend == "opencode-serve"
        and args.teacher_backend == "opencode-serve"
        and args.judge_model == args.teacher_model
        and _read_key(args.judge_api_key, args.judge_api_key_env, args.judge_api_key_file)
        == _read_key(args.teacher_api_key, args.teacher_api_key_env, args.teacher_api_key_file)
    ):
        judge = teacher
    else:
        judge = _make_provider(
            role="judge",
            backend=args.judge_backend,
            url=args.judge_url,
            model=args.judge_model,
            effort="high",
            api_key=_read_key(args.judge_api_key, args.judge_api_key_env, args.judge_api_key_file),
            timeout=args.timeout,
        )
    cfg = PipelineConfig(
        mode=args.mode,
        stage1_only=args.stage1_only,
        star_lookahead=args.star_lookahead,
        skip_stage1_style_norm=args.skip_stage1_style_norm,
        workers=args.workers,
        min_workers=args.min_workers,
        error_retry_passes=args.error_retry_passes,
        max_retries=args.max_retries,
        calibration_rate=args.calibration_rate,
        calibration_seed=args.seed,
        images_dir=Path(args.images_dir) if args.images_dir else None,
        base_temperature=args.base_temperature,
    )
    summary = run_pipeline(
        input_jsonl=Path(args.input),
        queue=queue,
        out_dir=out_dir,
        teacher_provider=teacher,
        base_provider=base,
        judge_provider=judge,
        calibration_provider=teacher,
        config=cfg,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    summary = summarize_out_dir(Path(args.out_dir))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_export_stage2(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir)
    q_path = Path(args.queue) if args.queue else out_dir / "queue.jsonl"
    s1_path = Path(args.stage1) if args.stage1 else out_dir / "stage1.jsonl"
    out_path = Path(args.output) if args.output else out_dir / "stage2_batch_input.jsonl"
    img_manifest = Path(args.images_manifest) if args.images_manifest else out_dir / "stage2_images_manifest.txt"
    stats = export_stage2_batch(
        input_jsonl=Path(args.input),
        queue_jsonl=q_path,
        stage1_jsonl=s1_path,
        output_jsonl=out_path,
        images_dir=Path(args.images_dir) if args.images_dir else None,
        images_manifest_path=img_manifest,
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


def cmd_clean_stage1(args: argparse.Namespace) -> int:
    env_files = [ROOT / ".env", ROOT / ".env.local"]
    if args.env_file:
        env_files.append(Path(args.env_file))
    _load_dotenv_files(env_files)
    out_dir = Path(args.out_dir)
    judge = _make_provider(
        role="judge",
        backend=args.judge_backend,
        url=args.judge_url,
        model=args.judge_model,
        effort=args.judge_effort,
        api_key=_read_key(args.judge_api_key, args.judge_api_key_env, args.judge_api_key_file),
        timeout=args.timeout,
        serve_pool=args.serve_pool,
    )
    stats = clean_stage1_residual_leaks(
        input_jsonl=Path(args.input),
        queue_jsonl=Path(args.queue) if args.queue else out_dir / "queue.jsonl",
        stage1_jsonl=Path(args.stage1) if args.stage1 else out_dir / "stage1.jsonl",
        judge_provider=judge,
        workers=args.workers,
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


def cmd_verify_stage2(args: argparse.Namespace) -> int:
    env_files = [ROOT / ".env", ROOT / ".env.local"]
    if args.env_file:
        env_files.append(Path(args.env_file))
    _load_dotenv_files(env_files)
    out_dir = Path(args.out_dir)
    judge = _make_provider(
        role="judge",
        backend=args.judge_backend,
        url=args.judge_url,
        model=args.judge_model,
        effort=args.judge_effort,
        api_key=_read_key(args.judge_api_key, args.judge_api_key_env, args.judge_api_key_file),
        timeout=args.timeout,
        serve_pool=args.serve_pool,
    )
    cfg = PipelineConfig(
        workers=args.workers,
        min_workers=args.min_workers,
        max_retries=args.max_retries,
        images_dir=Path(args.images_dir) if args.images_dir else None,
    )
    summary = verify_stage2_batch(
        input_jsonl=Path(args.input),
        out_dir=out_dir,
        stage2_outputs_jsonl=Path(args.stage2_outputs),
        judge_provider=judge,
        queue_jsonl=Path(args.queue) if args.queue else None,
        stage1_jsonl=Path(args.stage1) if args.stage1 else None,
        config=cfg,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    errors = int(summary["stage3_batch_run"]["errors_this_pass"])
    if errors:  # those turns have no verdict yet: run the same command again before the next Stage 2 round
        print(f"{errors} outputs were not verified (see stage3_errors.jsonl): run this command again", file=sys.stderr)
    return 2 if errors else 0


def cmd_merge_stage2(args: argparse.Namespace) -> int:
    stats = merge_stage2_batches(
        batch_inputs=[Path(p) for p in args.inputs],
        output_jsonl=Path(args.output),
        images_manifest_path=Path(args.images_manifest) if args.images_manifest else None,
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    acc_paths = [Path(p) for p in args.accepted]
    stats = apply_accepted_rewrites(
        input_jsonl=Path(args.input),
        accepted_jsonl=acc_paths,
        output_jsonl=Path(args.output),
        fallback_jsonl=Path(args.fallback) if args.fallback else None,
        include_fallbacks=args.include_fallbacks,
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    wrong = stats["rewrites_unapplied"] + stats["rewrites_applied_twice"]
    if wrong:  # the input is not the file the queue was made from, or two sessions share an id
        print(f"{wrong} accepted rewrites matched no turn or more than one: the output is not the set to train on", file=sys.stderr)
    return 2 if wrong else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="MinosFT v5 Autonomous Blind-Roleplay Guided Self-Distillation CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("extract", help="Extract deduplicated target turns into queue.jsonl")
    pe.add_argument("--input", required=True, help="Normalized sessions JSONL (e.g. data/interim/full_normalized_v7_translated.jsonl)")
    pe.add_argument("--out-dir", required=True, help="Output directory for queue.jsonl and run state")
    pe.add_argument("--scope", choices=("pilot30", "tier_a", "all", "opus55_long_horizon", "opus55_behavioral_roi", "zerothink_target"), default="pilot30")
    pe.add_argument("--v4-dir", default="data/processed_r2g_v4", help="Processed v4 dir for train/val split guard")
    pe.add_argument("--include-val", action="store_true", help="Include val sessions (never enabled for pilot30)")
    pe.add_argument("--max-turns", type=int, default=None)
    pe.add_argument("--exclude-queue", action="append", default=[], help="Existing queue.jsonl whose session_ids are excluded")
    pe.add_argument(
        "--exclude-benchmark", action="store_true",
        help="Exclude benchmark-path sessions (eval/analysis only; training includes benchmark logs by default)",
    )
    pe.set_defaults(func=cmd_extract)

    pv = sub.add_parser("verify-blindness", help="Verify 0 forbidden identity leaks across 100%% of queued Stage 1 payloads")
    pv.add_argument("--input", required=True)
    pv.add_argument("--queue", required=True)
    pv.add_argument("--images-dir", default="data/interim/images_v7")
    pv.set_defaults(func=cmd_verify_blindness)

    pr = sub.add_parser("run", help="Run the autonomous resumable guided self-distillation pipeline")
    pr.add_argument("--input", required=True)
    pr.add_argument("--out-dir", required=True)
    pr.add_argument("--queue", default=None, help="Defaults to <out-dir>/queue.jsonl")
    pr.add_argument("--images-dir", default="data/interim/images_v7")
    pr.add_argument("--mode", choices=("standard", "escalation"), default="standard")
    pr.add_argument("--stage1-only", action="store_true", help="Run Stage 1 blind Teacher only (async batch mode)")
    pr.add_argument("--star-lookahead", action="store_true", help="Opt-in privileged future lookahead for v5.1 STaR backfill (default: OFF, strictly causal [1..t-1] + action_t)")
    pr.add_argument("--workers", type=int, default=1, help="Max parallel worker threads for --stage1-only batch runs")
    pr.add_argument("--serve-pool", type=int, default=4, help="Number of opencode serve instances in pool for opencode-serve backend")
    pr.add_argument("--min-workers", type=int, default=2, help="AIMD minimum active slots when throttling on timeouts/429s")
    pr.add_argument("--error-retry-passes", type=int, default=2, help="Low-concurrency recovery passes for timed-out/failed Stage 1 turns")
    pr.add_argument("--skip-stage1-style-norm", action="store_true", help="Keep raw Mode 1B Dev Q&A answer (useful when testing Stage 1 without live Judge)")
    pr.add_argument("--max-retries", type=int, default=3)
    pr.add_argument("--calibration-rate", type=float, default=0.15)
    pr.add_argument("--seed", type=int, default=42)
    pr.add_argument("--limit", type=int, default=None)
    pr.add_argument("--timeout", type=int, default=300)
    pr.add_argument("--base-temperature", type=float, default=0.8)

    pr.add_argument("--env-file", default=None, help="Optional .env file path (auto-loads .env and .env.local from repo root)")
    pr.add_argument("--teacher-backend", choices=("claude-cli", "opencode-cli", "opencode-serve", "anthropic-api", "openai-compat", "mock"), default="opencode-serve")
    pr.add_argument("--teacher-bin", default="pure-claude", help="CLI binary/wrapper for claude-cli backend (default: pure-claude)")
    pr.add_argument("--teacher-url", default=None)
    pr.add_argument("--teacher-model", default="opencode-go/deepseek-v4.1-flash")
    pr.add_argument("--teacher-effort", default="default")
    pr.add_argument("--teacher-api-key", default=None)
    pr.add_argument("--teacher-api-key-env", default="MINOSFT_TEACHER_API_KEY")
    pr.add_argument("--teacher-api-key-file", default=None)

    pr.add_argument("--base-backend", choices=("openai-compat", "opencode-cli", "opencode-serve", "mock"), default="openai-compat")
    pr.add_argument("--base-url", default="http://127.0.0.1:8091/v1")
    pr.add_argument("--base-model", default="local")
    pr.add_argument("--base-api-key", default=None)
    pr.add_argument("--base-api-key-env", default="MINOSFT_BASE_API_KEY")
    pr.add_argument("--base-api-key-file", default=None)

    pr.add_argument("--judge-backend", choices=("openai-compat", "opencode-cli", "opencode-serve", "anthropic-api", "mock"), default="opencode-serve")
    pr.add_argument("--judge-url", default="https://api.deepseek.com/v1")
    pr.add_argument("--judge-model", default="opencode-go/muse-ember-1.1")
    pr.add_argument("--judge-api-key", default=None)
    pr.add_argument("--judge-api-key-env", default="MINOSFT_JUDGE_API_KEY")
    pr.add_argument("--judge-api-key-file", default=None)
    pr.set_defaults(func=cmd_run)

    ps = sub.add_parser("status", help="Summarize progress, pass rates, and calibration metrics")
    ps.add_argument("--out-dir", required=True)
    ps.set_defaults(func=cmd_status)

    px = sub.add_parser("export-stage2-batch", help="Export sanitized self-contained Stage 2 batch JSONL for Colab A100")
    px.add_argument("--input", required=True)
    px.add_argument("--out-dir", required=True)
    px.add_argument("--queue", default=None)
    px.add_argument("--stage1", default=None)
    px.add_argument("--output", default=None)
    px.add_argument("--images-dir", default="data/interim/images_v7")
    px.add_argument("--images-manifest", default=None)
    px.set_defaults(func=cmd_export_stage2)

    pc = sub.add_parser("clean-stage1", help="Run targeted Context-Aware Language Self-Review on residual Stage 1 leaks")
    pc.add_argument("--input", required=True)
    pc.add_argument("--out-dir", required=True)
    pc.add_argument("--queue", default=None)
    pc.add_argument("--stage1", default=None)
    pc.add_argument("--env-file", default=None)
    pc.add_argument("--workers", type=int, default=8)
    pc.add_argument("--serve-pool", type=int, default=2)
    pc.add_argument("--timeout", type=int, default=180)
    pc.add_argument("--judge-backend", choices=("openai-compat", "opencode-cli", "opencode-serve", "anthropic-api", "mock"), default="opencode-serve")
    pc.add_argument("--judge-url", default="https://api.deepseek.com/v1")
    pc.add_argument("--judge-model", default="opencode-go/deepseek-v4.1-flash")
    pc.add_argument("--judge-effort", default="default")
    pc.add_argument("--judge-api-key", default=None)
    pc.add_argument("--judge-api-key-env", default="MINOSFT_JUDGE_API_KEY")
    pc.add_argument("--judge-api-key-file", default=None)
    pc.set_defaults(func=cmd_clean_stage1)

    pv2 = sub.add_parser("verify-stage2-batch", help="Run parallel Stage 3A/3B verification on Colab A100 Stage 2 outputs")
    pv2.add_argument("--input", required=True)
    pv2.add_argument("--out-dir", required=True)
    pv2.add_argument("--stage2-outputs", required=True)
    pv2.add_argument("--queue", default=None)
    pv2.add_argument("--stage1", default=None)
    pv2.add_argument("--images-dir", default="data/interim/images_v7")
    pv2.add_argument("--env-file", default=None)
    pv2.add_argument("--workers", type=int, default=64)
    pv2.add_argument("--min-workers", type=int, default=8)
    pv2.add_argument("--serve-pool", type=int, default=4)
    pv2.add_argument("--max-retries", type=int, default=3)
    pv2.add_argument("--timeout", type=int, default=240)
    pv2.add_argument("--judge-backend", choices=("openai-compat", "opencode-cli", "opencode-serve", "anthropic-api", "mock"), default="opencode-serve")
    pv2.add_argument("--judge-url", default="https://api.deepseek.com/v1")
    pv2.add_argument("--judge-model", default="opencode-go/muse-ember-1.1")
    pv2.add_argument("--judge-effort", default="default")
    pv2.add_argument("--judge-api-key", default=None)
    pv2.add_argument("--judge-api-key-env", default="MINOSFT_JUDGE_API_KEY")
    pv2.add_argument("--judge-api-key-file", default=None)
    pv2.set_defaults(func=cmd_verify_stage2)

    pm = sub.add_parser("merge-stage2-batches", help="Merge multiple exported Stage 2 batch files (e.g. v5 + v5.1) for a single Colab A100 run")
    pm.add_argument("--inputs", nargs="+", required=True, help="Two or more stage2_batch_input.jsonl files")
    pm.add_argument("--output", required=True, help="Merged output stage2_batch_input.jsonl path")
    pm.add_argument("--images-manifest", default=None, help="Merged unique image filenames manifest path")
    pm.set_defaults(func=cmd_merge_stage2)

    pa = sub.add_parser("apply", help="Apply accepted rewrites onto normalized sessions before 03_filter_rebalance.py")
    pa.add_argument("--input", required=True)
    pa.add_argument("--accepted", action="append", required=True, help="Accepted JSONL path (repeatable for v5 + v5.1)")
    pa.add_argument("--output", required=True)
    pa.add_argument("--fallback", default=None)
    pa.add_argument("--include-fallbacks", action="store_true")
    pa.set_defaults(func=cmd_apply)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
