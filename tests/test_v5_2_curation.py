"""Deterministic v5.2 curation funnel tests."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest
import yaml

from scripts.v5_distill.curate_v5_2 import (
    _read_jsonl,
    curate_pool,
    load_input_line_map,
    main,
    selected_gate_counts,
    tag_example,
)
from scripts.v5_distill.extractor import compute_session_id


def _messages(prompt: str, *, tool: str = "Read", args: dict | None = None,
              think: str = "I will inspect parser.py before making the edit.",
              final: str = "The change is verified by the focused test.") -> list[dict]:
    return [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": "", "reasoning_content": think,
         "tool_calls": [{"id": "c1", "type": "function",
                         "function": {"name": tool, "arguments": args or {"file_path": "parser.py"}}}], "train": True},
        {"role": "tool", "tool_call_id": "c1", "content": "ok"},
        {"role": "assistant", "content": final, "reasoning_content": "I checked the result.", "train": True},
    ]


def _example(session: str, prompt: str, *, tokens: int = 100, effort: str = "high",
             tool: str = "Read", args: dict | None = None, think: str = "I will inspect parser.py before making the edit.",
             final: str = "The change is verified by the focused test.", images: bool = False) -> dict:
    messages = _messages(prompt, tool=tool, args=args, think=think, final=final)
    if images:
        messages[2]["images"] = ["shot.png"]
    return {"messages": messages, "tools": [], "reasoning_effort": effort,
            "metadata": {"session": session, "tokens": tokens, "slice": "tool", "opening": False}}


def test_v5_2_curation_filters_gates_and_caps_deterministically():
    rows = [
        (_example("sidA", "Fix parser A1"), 10),
        (_example("sidA", "Fix parser A2"), 10),
        (_example("sidA", "Fix parser A3"), 10),
        (_example("sidB", "Benchmark task"), 20),
        (_example("sidC", "Workflow task"), 30),
        (_example("sidD", "Empty thinking", think=""), 40),
        (_example("sidE", "Too big", tokens=40000), 50),
        (_example("sidF", "Duplicate task"), 60),
        (_example("sidF", "Duplicate task"), 60),
        (_example("sidG", "UI and test task", tool="Bash", args={"command": "pytest tests -q"}, images=True), 70),
        (_example("sidH", "Orchestrate task", tool="Agent"), 80),
    ]
    # make the duplicate pair byte-identical apart from the session metadata (same sid)
    rows[8] = (json.loads(json.dumps(rows[7][0])), 60)
    pool = [r[0] for r in rows]
    input_lines = {r[0]["metadata"]["session"]: r[1] for r in rows}
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 10,
                          "mega_examples_per_session": {"sidA": 1}, "exclude_benchmark": True}}
    curated, manifest = curate_pool(
        pool, input_lines=input_lines, rules=rules,
        triage_rows=[{"line": 30, "disposition": "exclude_workflow_or_subagent"}],
        benchmark_lines={20},
    )
    assert manifest["status"] == "preview_filtered_pool"
    assert manifest["candidate_count"] == 11
    assert manifest["selected_count"] == 3
    assert {x["session_line"] for x in manifest["items"]} == {10, 60, 70}
    assert manifest["excluded_counts"] == {
        "benchmark": 1,
        "triage_exclude_workflow_or_subagent": 1,
        "empty_thinking": 1,
        "over_token_limit": 1,
        "duplicate_messages": 1,
        "orchestration_tool": 1,
        "over_session_limit": 2,
    }
    assert manifest["caps"]["mega_cap_hits"] == 2
    assert manifest["audit"]["benchmark_selected"] == 0
    assert manifest["gates"]["empty_thinking_selected"] == 0
    assert manifest["gates"]["over_token_limit_selected"] == 0
    assert manifest["coverage"]["by_tag"].get("image", 0) >= 1
    assert manifest["coverage"]["by_tag"].get("test", 0) >= 1
    assert all("orchestration" not in x["content_tags"] for x in manifest["items"])
    assert set(curated[0]) == {"messages", "tools", "reasoning_effort", "metadata"}
    assert len({json.dumps(x["messages"], sort_keys=True) for x in curated}) == len(curated)
    # deterministic order by session line then pool index
    assert [x["session_line"] for x in manifest["items"]] == [10, 60, 70]


def test_v5_2_curation_includes_benchmark_by_default():
    """Adaptive Thinking policy 2026-12-29: benchmark logs are training data unless explicitly excluded."""
    pool = [_example("sidA", "Fix parser task"), _example("sidB", "Benchmark task")]
    curated, manifest = curate_pool(
        pool,
        input_lines={"sidA": 1, "sidB": 2},
        rules={"examples": {"max_tokens": 32768, "max_examples_per_session": 10}},
        triage_rows=[],
        benchmark_lines={2},
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidA", "sidB"}
    assert manifest["excluded_counts"].get("benchmark", 0) == 0
    assert manifest["audit"]["benchmark_selected"] == 1
    assert manifest["inputs"]["exclude_benchmark"] is False
    by_sid = {x["metadata"]["session"]: x for x in curated}
    assert by_sid["sidB"]["metadata"]["source_kind"] == "benchmark"
    assert by_sid["sidA"]["metadata"]["source_kind"] == "real_project"
    assert by_sid["sidA"]["metadata"]["task_family"] == "swe_deep_codebase"
    item = next(i for i in manifest["items"] if i["session"] == "sidB")
    assert item["benchmark"] is True
    assert item["source_kind"] == "benchmark"
    assert "benchmark" in item["content_tags"]


def test_v5_2_curation_legacy_benchmark_eval_only_triage_does_not_block_included_benchmark():
    pool = [
        _example("sidA", "Real task"),
        _example("sidB", "Benchmark task"),
        _example("sidC", "Unclassified flagged task"),
    ]
    triage_rows = [
        {"line": 2, "disposition": "exclude_benchmark_eval_only"},
        {"line": 3, "disposition": "exclude_benchmark_eval_only"},
    ]
    curated, manifest = curate_pool(
        pool,
        input_lines={"sidA": 1, "sidB": 2, "sidC": 3},
        rules={"examples": {"max_tokens": 32768, "max_examples_per_session": 10}},
        triage_rows=triage_rows,
        benchmark_lines={2},
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidA", "sidB"}
    assert manifest["audit"]["benchmark_selected"] == 1
    assert manifest["excluded_counts"].get("triage_exclude_benchmark_eval_only") == 1


def test_v5_2_curation_annotates_policy_metadata_from_prompt_path_and_excludes_on_request():
    prompt = (
        r"Build a multi-file Vite + React + TypeScript + Tailwind CSS developer documentation portal "
        r"inside `<REPO>/Opus 5.6\Frontend-Benchmark\o17 - React + Tailwind Developer Documentation & API Reference Portal`."
    )
    ex = _example(
        "sidFront", prompt, tool="Write",
        args={"file_path": "src/App.tsx", "content": "export default function App() {}"},
        final="Implemented the interactive portal and verified it.",
    )
    ex["metadata"]["model"] = "claude-opus-5-6"
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 10}}
    curated, manifest = curate_pool(
        [ex], input_lines={"sidFront": 10}, rules=rules, triage_rows=[], benchmark_lines=set(),
    )
    assert len(curated) == 1
    meta = curated[0]["metadata"]
    assert meta["source_kind"] == "benchmark"
    assert meta["benchmark_pack"] == "Frontend-Benchmark"
    assert meta["task_family"] == "taste_frontend_3d"
    assert meta["primary_quota_group"] == "taste_frontend_3d"
    assert meta["effort"] == "xhigh"
    assert meta["task_tier"] == "T3"
    assert meta["tier_phase"] == "initial_plan"
    assert manifest["audit"]["benchmark_selected"] == 1
    item = manifest["items"][0]
    assert item["benchmark"] is True and item["benchmark_pack"] == "Frontend-Benchmark"
    assert item["task_family"] == "taste_frontend_3d" and item["effort"] == "xhigh"
    assert manifest["coverage"]["by_primary_quota_group"].get("taste_frontend_3d") == 1

    excluded_curated, excluded_manifest = curate_pool(
        [ex], input_lines={"sidFront": 10},
        rules={"examples": {**rules["examples"], "exclude_benchmark": True}},
        triage_rows=[], benchmark_lines=set(),
    )
    assert excluded_curated == []
    assert excluded_manifest["excluded_counts"]["benchmark"] == 1


def test_v5_2_curation_consumes_upstream_benchmark_metadata_when_prompt_is_sanitized():
    prompt = (
        r"Build a multi-file Vite + React + TypeScript + Tailwind CSS developer documentation portal "
        r"inside `E:/src/workspace\o17 - React + Tailwind Developer Documentation & API Reference Portal`."
    )
    ex = _example(
        "sidSanitized", prompt, tool="Write",
        args={"file_path": "src/App.tsx", "content": "export default function App() {}"},
        final="Implemented the interactive portal and verified it.",
    )
    ex["metadata"].update({
        "model": "claude-opus-5-6",
        "source_kind": "benchmark",
        "benchmark_pack": "Frontend-Benchmark",
        "source_effort": "xhigh",
        "effort": "xhigh",
        "effort_evidence": "path:Frontend-Benchmark:o17",
    })
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 10}}
    curated, manifest = curate_pool(
        [ex], input_lines={"sidSanitized": 10}, rules=rules, triage_rows=[], benchmark_lines=set(),
    )
    meta = curated[0]["metadata"]
    assert meta["source_kind"] == "benchmark"
    assert meta["benchmark_pack"] == "Frontend-Benchmark"
    assert meta["task_family"] == "taste_frontend_3d"
    assert meta["effort"] == "xhigh"
    assert meta["effort_evidence"] == "path:Frontend-Benchmark:o17"
    assert manifest["audit"]["benchmark_selected"] == 1

    excluded_curated, excluded_manifest = curate_pool(
        [ex], input_lines={"sidSanitized": 10},
        rules={"examples": {**rules["examples"], "exclude_benchmark": True}},
        triage_rows=[], benchmark_lines=set(),
    )
    assert excluded_curated == []
    assert excluded_manifest["excluded_counts"]["benchmark"] == 1


def test_v5_2_curation_tag_example_and_input_line_map(tmp_path: Path):
    rec = {"messages": _messages("Implement the UI fix."), "metadata": {"source": "claude", "model": "m"}}
    input_path = tmp_path / "input.jsonl"
    input_path.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    line_map = load_input_line_map(input_path)
    assert len(line_map) == 1 and next(iter(line_map.values())) == 0
    ex = _example("sidG", "Fix CSS and run tests", tool="Bash", args={"command": "pytest -q"}, images=True,
                  final="I verified the screenshot and the focused test, though mobile was not tested.")
    tags = tag_example(ex)
    assert "image" in tags and "test" in tags and "honest_end" in tags
    assert "orchestration" not in tags


def test_v5_2_curation_cli_writes_curated_and_manifest(tmp_path: Path):
    rec = {"messages": _messages("Fix parser.py"), "metadata": {"source": "claude", "model": "m"}}
    sid = compute_session_id(rec["messages"])
    inp = tmp_path / "input.jsonl"
    inp.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    pool = tmp_path / "pool.jsonl"
    pool.write_text(json.dumps(_example(sid, "Fix parser.py")) + "\n", encoding="utf-8")
    cfg = tmp_path / "rules.yaml"
    cfg.write_text(json.dumps({"examples": {"max_tokens": 32768, "max_examples_per_session": 10}}), encoding="utf-8")
    triage = tmp_path / "triage.json"
    triage.write_text(json.dumps({"rows": []}), encoding="utf-8")
    bench = tmp_path / "bench.json"
    bench.write_text(json.dumps({"v8_2": {"sessions": []}}), encoding="utf-8")
    out = tmp_path / "curated"
    assert main(["--pool", str(pool), "--input", str(inp), "--config", str(cfg), "--triage", str(triage),
                 "--benchmark-audit", str(bench), "--out-dir", str(out)]) == 0
    manifest = json.loads((out / "curation.json").read_text(encoding="utf-8"))
    assert manifest["selected_count"] == 1
    rows = [json.loads(l) for l in (out / "curated_v5_2.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 1 and rows[0]["metadata"]["session"] == sid


def test_v5_2_curation_reads_pool_rows_with_line_separators(tmp_path: Path):
    p = tmp_path / "pool.jsonl"
    p.write_text(json.dumps({"text": "before\u2028after"}, ensure_ascii=False) + "\n", encoding="utf-8")
    assert _read_jsonl(p) == [{"text": "before\u2028after"}]


def test_v5_2_curation_trims_to_max_selected_respecting_session_minima():
    pool = (
        [_example("sidA", f"Fix parser A{i}") for i in range(3)]
        + [_example("sidB", f"Fix parser B{i}") for i in range(2)]
        + [_example("sidC", f"Fix parser C{i}") for i in range(2)]
    )
    input_lines = {"sidA": 10, "sidB": 20, "sidC": 30}
    rules = {"examples": {
        "max_tokens": 32768, "max_examples_per_session": 10,
        "mega_min_examples": {"sidA": 2, "sidB": 1, "sidC": 1},
    }}
    curated, manifest = curate_pool(
        pool, input_lines=input_lines, rules=rules, triage_rows=[], benchmark_lines=set(), max_selected=4,
    )
    counts = Counter(x["metadata"]["session"] for x in curated)
    assert manifest["selected_count"] == 4
    assert dict(counts) == {"sidA": 2, "sidB": 1, "sidC": 1}
    assert manifest["excluded_counts"]["quota_trim"] == 3
    assert manifest["gates"]["mega_quota_ok"] is True
    assert manifest["caps"]["quota_trimmed"] == 3


def test_v5_2_curation_keeps_the_opening_and_highest_density_examples_before_capping():
    """#99/#80: a capped session keeps its opening window and its densest windows, not just the earliest rows."""
    opening = _example("sidA", "Opening", tokens=1000, think="short", final="The opening window is verified.")
    opening["metadata"]["opening"] = True
    low = _example("sidA", "Low density early", tokens=1000, think="one", final="The low-density window is verified.")
    high = _example("sidA", "High density later", tokens=1000, think="x" * 500,
                    final="The high-density window is verified.")
    pool = [low, opening, high]
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 2}}
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10}, rules=rules, triage_rows=[], benchmark_lines=set(),
    )
    prompts = [x["messages"][0]["content"] for x in curated]
    assert prompts == ["Opening", "High density later"]
    assert manifest["excluded_counts"]["over_session_limit"] == 1
    assert [x["pool_index"] for x in manifest["items"]] == [1, 2]


def test_v5_2_curation_gate_counts_are_computed_from_selected_examples():
    good = _example("sidGood", "Good task")
    benchmark = _example("sidBench", "Benchmark task")
    over = _example("sidOver", "Over token task", tokens=40000)
    empty = _example("sidEmpty", "Empty thinking task", think="")
    orchestration = _example("sidOrch", "Orchestration task", tool="Agent")
    broken = _example("sidBroken", "See httpC:/work.com/Slow-Inc/MinosFT")
    dup_a = _example("sidDup", "Duplicate task")
    dup_b = json.loads(json.dumps(dup_a))
    selected = [good, benchmark, over, empty, orchestration, broken, dup_a, dup_b]
    input_lines = {x["metadata"]["session"]: i for i, x in enumerate(selected, start=1)}
    counts = selected_gate_counts(
        selected,
        input_lines=input_lines,
        benchmark_lines={input_lines["sidBench"]},
        max_tokens=32768,
    )
    assert counts == {
        "benchmark_selected": 1,
        "empty_thinking_selected": 1,
        "over_token_limit_selected": 1,
        "duplicate_messages_selected": 1,
        "orchestration_selected": 1,
        "malformed_url_selected": 1,
    }


def test_v5_2_curation_fails_closed_on_malformed_url_fragments():
    pool = [_example("sidBroken", "See httpC:/work.com/Slow-Inc/MinosFT")]
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 10}}
    with pytest.raises(ValueError, match="malformed URL"):
        curate_pool(pool, input_lines={"sidBroken": 10}, rules=rules, triage_rows=[], benchmark_lines=set())


def test_v5_2_curation_reports_mega_min_supply_shortfalls():
    pool = [_example("sidA", f"Fix parser A{i}") for i in range(2)]
    rules = {"examples": {
        "max_tokens": 32768, "max_examples_per_session": 10,
        "mega_min_examples": {"sidA": 4},
    }}
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10}, rules=rules, triage_rows=[], benchmark_lines=set(),
    )
    assert len(curated) == 2
    assert manifest["gates"]["mega_min_ok"] is False
    assert manifest["gates"]["mega_min_shortfall_count"] == 1
    assert manifest["caps"]["mega_min_shortfalls"] == {
        "sidA": {"minimum": 4, "available": 2, "selected": 2, "shortfall": 2},
    }


def test_v5_2_curation_requires_explicit_triage_and_benchmark_audits(tmp_path: Path):
    pool = [_example("sidA", "Fix parser.py")]
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 10}}
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10}, rules=rules, triage_rows=None, benchmark_lines=set())
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10}, rules=rules, triage_rows=[], benchmark_lines=None)
    with pytest.raises(SystemExit):
        main(["--pool", str(tmp_path / "pool.jsonl"), "--input", str(tmp_path / "input.jsonl"),
              "--config", str(tmp_path / "rules.yaml"), "--out-dir", str(tmp_path / "out")])


def test_v5_2_config_loads_with_approved_deltas_and_pinned_hash():
    config_path = Path(__file__).resolve().parents[1] / "configs" / "filter_rules_v5_2.yaml"
    raw = config_path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "f3746b77da7ef439079895ea591af1428a52ad5eb90caea470650645bce3a982"
    cfg = yaml.safe_load(raw)["examples"]
    assert cfg["min_taught_chars_per_token"] == 0.10
    assert cfg["exclude_benchmark"] is False
    assert cfg["max_examples_per_session"] == 10
    assert cfg["efficiency"]["readonly_think_chars"] == 1600
    assert cfg["efficiency"]["unteach_bash_file_writes"] is False
    assert len(cfg["mega_examples_per_session"]) == 18
    assert len(cfg["mega_min_examples"]) == 17


def test_v5_2_curation_keeps_claude_behavior_and_language_but_rejects_non_claude_behavior():
    claude_behavior = _example("sidClaudeBehavior", "Fix parser behavior")
    claude_behavior["metadata"]["model"] = "claude-opus-5-6"
    gemini_behavior = _example("sidGeminiBehavior", "Fix parser as Gemini")
    gemini_behavior["metadata"]["model"] = "gemini-4-neon-high"
    gemini_language = {
        "messages": [
            {"role": "user", "content": "Explain Thai tone in this sentence."},
            {"role": "assistant", "content": "ประโยคนี้ใช้ภาษาที่กระชับและสุภาพ", "reasoning_content": "", "train": True},
        ],
        "tools": [],
        "reasoning_effort": "off",
        "metadata": {"session": "sidGeminiLanguage", "tokens": 40, "slice": "language",
                     "opening": False, "model": "gemini-4-neon-high"},
    }
    fable_language = {
        "messages": [
            {"role": "user", "content": "Explain latency versus memory tradeoff."},
            {"role": "assistant", "content": "Lower latency usually trades memory headroom for caching; state the budget first.",
             "reasoning_content": "", "train": True},
        ],
        "tools": [],
        "reasoning_effort": "off",
        "metadata": {"session": "sidFableLanguage", "tokens": 40, "slice": "language",
                     "opening": False, "model": "claude-fable-5-2"},
    }
    pool = [claude_behavior, gemini_behavior, gemini_language, fable_language]
    input_lines = {r["metadata"]["session"]: i for i, r in enumerate(pool, start=1)}
    curated, manifest = curate_pool(
        pool, input_lines=input_lines,
        rules={"examples": {"max_tokens": 32768, "max_examples_per_session": 10}},
        triage_rows=[], benchmark_lines=set(),
    )
    assert {x["metadata"]["session"] for x in curated} == {
        "sidClaudeBehavior", "sidGeminiLanguage", "sidFableLanguage",
    }
    assert manifest["excluded_counts"]["non_claude_behavior"] == 1
