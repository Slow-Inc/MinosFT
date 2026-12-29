"""Deterministic v5.2 curation funnel tests."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from scripts.v5_distill.curate_v5_2 import _read_jsonl, curate_pool, load_input_line_map, main, tag_example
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
                          "mega_examples_per_session": {"sidA": 1}}}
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
    assert manifest["gates"]["benchmark_selected"] == 0
    assert manifest["gates"]["empty_thinking_selected"] == 0
    assert manifest["gates"]["over_token_limit_selected"] == 0
    assert manifest["coverage"]["by_tag"].get("image", 0) >= 1
    assert manifest["coverage"]["by_tag"].get("test", 0) >= 1
    assert all("orchestration" not in x["content_tags"] for x in manifest["items"])
    assert set(curated[0]) == {"messages", "tools", "reasoning_effort", "metadata"}
    assert len({json.dumps(x["messages"], sort_keys=True) for x in curated}) == len(curated)
    # deterministic order by session line then pool index
    assert [x["session_line"] for x in manifest["items"]] == [10, 60, 70]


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
    curated, manifest = curate_pool(pool, input_lines=input_lines, rules=rules, max_selected=4)
    counts = Counter(x["metadata"]["session"] for x in curated)
    assert manifest["selected_count"] == 4
    assert dict(counts) == {"sidA": 2, "sidB": 1, "sidC": 1}
    assert manifest["excluded_counts"]["quota_trim"] == 3
    assert manifest["gates"]["mega_quota_ok"] is True
    assert manifest["caps"]["quota_trimmed"] == 3
