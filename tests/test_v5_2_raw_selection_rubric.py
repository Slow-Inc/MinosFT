"""Rubric v1.12 raw-selection compliance: tags, annotations, routes, coverage and manifest."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from scripts.v5_distill.curate_v5_2 import curate_pool, main
from scripts.v5_distill.extractor import compute_session_id
from scripts.v5_distill.rubric_v1_12 import (
    BEHAVIOR_TAGS,
    EXTENSION_BEHAVIORS,
    PARENT_BEHAVIORS,
    RUBRIC_COVERAGE_FLOORS,
    RUBRIC_VERSION,
    load_rubric_document,
    normalize_behavior_tags,
    parent_behavior,
    route_violation,
    validate_primary_behavior,
)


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
             final: str = "The change is verified by the focused test.") -> dict:
    return {"messages": _messages(prompt, tool=tool, args=args, think=think, final=final), "tools": [],
            "reasoning_effort": effort,
            "metadata": {"session": session, "tokens": tokens, "slice": "tool", "opening": False}}


def _annotation(index: int, tags: list[str], primary: str, *, review_only: bool = False) -> dict:
    return {
        "pool_index": index,
        "behavior_tags": tags,
        "primary_behavior": primary,
        "keep": True,
        "keep_reason": "evidence shows the behavior",
        "evidence_spans": ["msg1 tool call", "msg2 observed result"],
        "review_only": review_only,
    }


def _rules() -> dict:
    return {"examples": {"max_tokens": 32768, "max_examples_per_session": 10}}


def test_rubric_v1_12_constants_validation_and_document_fingerprint():
    assert RUBRIC_VERSION == "coder-behavior-rubric-v1.12-2026-12-30"
    assert len(PARENT_BEHAVIORS) == 43 and PARENT_BEHAVIORS[0] == "B1" and PARENT_BEHAVIORS[-1] == "B43"
    for tag in ("B17.stop_loss", "B20.integrity", "B24.minimal", "B32.pushback", "B22.clean", "B43.visual_refs"):
        assert tag in BEHAVIOR_TAGS
    assert "B44" not in BEHAVIOR_TAGS and "B17.unknown" not in BEHAVIOR_TAGS
    assert normalize_behavior_tags(["B17.stop_loss", " B17 ", "B17.stop_loss"]) == ["B17", "B17.stop_loss"]
    assert validate_primary_behavior("B17", ["B17.stop_loss"]) == "B17"
    assert parent_behavior("B17.stop_loss") == "B17"
    with pytest.raises(ValueError):
        normalize_behavior_tags([])
    with pytest.raises(ValueError):
        normalize_behavior_tags(["B44"])
    with pytest.raises(ValueError):
        normalize_behavior_tags("B17")
    with pytest.raises(ValueError):
        validate_primary_behavior("B20", ["B17.stop_loss"])
    doc = load_rubric_document()
    assert doc["version"] == RUBRIC_VERSION
    assert len(doc["sha256"]) == 64
    assert doc["sha256"] == hashlib.sha256(Path(doc["path"]).read_bytes()).hexdigest()
    assert RUBRIC_COVERAGE_FLOORS["B1"] == 15
    assert RUBRIC_COVERAGE_FLOORS["B37"] == 8
    assert RUBRIC_COVERAGE_FLOORS["B41"] == 8
    assert RUBRIC_COVERAGE_FLOORS["B43"] == 8
    assert RUBRIC_COVERAGE_FLOORS["B38.external_docs"] == 8
    assert RUBRIC_COVERAGE_FLOORS["B34"] == 6


def test_rubric_catalog_matches_frozen_audit_table_and_floor_keys():
    audit = (Path(__file__).resolve().parents[1] / "docs" / "research" / "2026-12-30-coder-behavior-target-audit.md").read_text(encoding="utf-8")
    section = audit.split("## 4. Extension clauses", 1)[1].split("## 5.", 1)[0]
    documented = set(re.findall(r"^\| `(B\d+\.[a-z0-9_]+)` \|", section, re.M))
    assert documented == set(EXTENSION_BEHAVIORS) and len(EXTENSION_BEHAVIORS) == 65
    assert set(PARENT_BEHAVIORS) == {f"B{i}" for i in range(1, 44)}
    assert set(RUBRIC_COVERAGE_FLOORS) <= BEHAVIOR_TAGS


def test_rubric_routing_gates_benchmark_and_review_only_lanes():
    assert route_violation(["B17.stop_loss"], source_kind="real_project") is None
    assert route_violation(["B37.review"], source_kind="real_project", review_only=True) is None
    assert route_violation(["B36.commit"], source_kind="real_project", review_only=True)
    assert route_violation(["B36"], source_kind="benchmark")
    assert route_violation(["B28.risk_stop"], source_kind="benchmark")
    for tag in ("B30", "B35", "B39"):
        assert route_violation([tag], source_kind="benchmark")
    for tag in ("B21.compact", "B40.resource", "B41.verify_ops"):
        assert route_violation([tag], source_kind="benchmark")
    assert route_violation(["B38.local_docs"], source_kind="benchmark")
    assert route_violation(["B43.visual_refs"], source_kind="benchmark") is None


def test_curate_preview_records_rubric_version_without_annotations():
    pool = [_example("sidA", "Fix parser A"), _example("sidB", "Fix parser B")]
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(),
        triage_rows=[], benchmark_lines=set(),
    )
    assert len(curated) == 2
    assert manifest["rubric_version"] == RUBRIC_VERSION
    assert manifest["rubric"]["mode"] == "preview_unannotated"
    assert manifest["rubric"]["enforced"] is False
    assert manifest["rubric"]["document"]["version"] == RUBRIC_VERSION
    assert "behavior_tags" not in curated[0]["metadata"]


def test_curate_annotations_record_tags_reasons_coverage_and_rejections():
    pool = [
        _example("sidA", "Fix parser A"),
        _example("sidB", "Fix parser B"),
        _example("sidC", "Fix parser C"),
    ]
    annotations = [
        _annotation(0, ["B17", "B17.stop_loss"], "B17"),
        _annotation(1, ["B20.integrity"], "B20"),
        {"pool_index": 2, "behavior_tags": ["B24.minimal"], "primary_behavior": "B24",
         "keep": False, "reject_reason": "incidental edit outside task scope"},
    ]
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10, "sidB": 20, "sidC": 30}, rules=_rules(),
        triage_rows=[], benchmark_lines=set(), annotations=annotations, require_rubric=True,
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidA", "sidB"}
    assert manifest["rubric_version"] == RUBRIC_VERSION
    assert manifest["rubric"]["mode"] == "annotated"
    assert manifest["rubric"]["enforced"] is True
    by_sid = {x["metadata"]["session"]: x for x in curated}
    assert by_sid["sidA"]["metadata"]["behavior_tags"] == ["B17", "B17.stop_loss"]
    assert by_sid["sidA"]["metadata"]["primary_behavior"] == "B17"
    assert by_sid["sidA"]["metadata"]["rubric_version"] == RUBRIC_VERSION
    assert by_sid["sidA"]["metadata"]["keep_reason"] == "evidence shows the behavior"
    assert by_sid["sidA"]["metadata"]["evidence_spans"] == ["msg1 tool call", "msg2 observed result"]
    assert by_sid["sidB"]["metadata"]["behavior_tags"] == ["B20.integrity"]
    items = {i["pool_index"]: i for i in manifest["items"]}
    assert items[0]["keep_reason"] == "evidence shows the behavior"
    assert items[0]["evidence_spans"] == ["msg1 tool call", "msg2 observed result"]
    assert items[0]["behavior_tags"] == ["B17", "B17.stop_loss"]
    assert manifest["excluded_counts"]["rubric_reject"] == 1
    assert manifest["rubric_rejections"][0]["pool_index"] == 2
    assert "incidental edit" in manifest["rubric_rejections"][0]["reject_reason"]
    assert manifest["coverage"]["by_behavior_tag"] == {"B17": 1, "B17.stop_loss": 1, "B20.integrity": 1}
    assert manifest["coverage"]["by_parent_behavior"]["B17"] == 1
    assert manifest["coverage"]["by_parent_behavior"]["B20"] == 1
    assert manifest["coverage"]["by_primary_behavior"]["B17"] == 1
    assert "B1" in manifest["coverage"]["behavior_floor_shortfalls"]
    assert manifest["coverage"]["behavior_floor_shortfalls"]["B20"]["shortfall"] == 11
    assert manifest["provenance"]["pool_sha256"] and len(manifest["provenance"]["pool_sha256"]) == 64
    assert manifest["provenance"]["annotations_sha256"]


def test_curate_require_rubric_fails_closed_and_rejects_invalid_annotations():
    pool = [_example("sidA", "Fix parser A"), _example("sidB", "Fix parser B")]
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(),
                    triage_rows=[], benchmark_lines=set(), require_rubric=True)
    with pytest.raises(ValueError):
        curate_pool(
            pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(),
            triage_rows=[], benchmark_lines=set(),
            annotations=[_annotation(0, ["B17"], "B17")], require_rubric=True,
        )
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(),
        triage_rows=[], benchmark_lines=set(),
        annotations=[_annotation(0, ["B17"], "B17")], require_rubric=False,
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidA"}
    assert manifest["excluded_counts"]["unannotated"] == 1
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(),
                    triage_rows=[], benchmark_lines=set(),
                    annotations=[{"pool_index": 0, "behavior_tags": ["B17"], "primary_behavior": "B17",
                                  "keep": True, "evidence_spans": ["msg1"]}], require_rubric=True)
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(),
                    triage_rows=[], benchmark_lines=set(),
                    annotations=[{"pool_index": 0, "behavior_tags": ["B44"], "primary_behavior": "B17",
                                  "keep": True, "keep_reason": "x", "evidence_spans": ["msg1"]}], require_rubric=True)


def test_curate_invalid_annotation_fails_closed_even_when_candidate_gated_out():
    pool = [_example("sidA", "Orchestrate task", tool="Agent")]
    annotations = [{"pool_index": 0, "behavior_tags": ["B44"], "primary_behavior": "B17",
                    "keep": True, "keep_reason": "x", "evidence_spans": ["msg1"]}]
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10}, rules=_rules(), triage_rows=[],
                    benchmark_lines=set(), annotations=annotations, require_rubric=True)


def test_curate_annotations_reject_non_int_duplicate_and_unknown_pool_indices():
    pool = [_example("sidA", "Fix parser A"), _example("sidB", "Fix parser B")]
    for bad in (True, 1.9, "0"):
        with pytest.raises(ValueError):
            curate_pool(pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(), triage_rows=[],
                        benchmark_lines=set(), annotations=[_annotation(bad, ["B17"], "B17")], require_rubric=True)
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(), triage_rows=[],
                    benchmark_lines=set(), annotations=[_annotation(0, ["B17"], "B17"), _annotation(0, ["B20.integrity"], "B20")],
                    require_rubric=True)
    with pytest.raises(ValueError):
        curate_pool(pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(), triage_rows=[],
                    benchmark_lines=set(), annotations=[_annotation(99, ["B17"], "B17")], require_rubric=True)


def test_curate_routes_reject_benchmark_and_review_only_violations():
    pool = [
        _example("sidA", "Fix parser A"),
        _example("sidB", "Benchmark task"),
        _example("sidC", "Review task"),
    ]
    annotations = [
        _annotation(0, ["B36.commit"], "B36", review_only=True),
        _annotation(1, ["B36"], "B36"),
        _annotation(2, ["B37.review"], "B37", review_only=True),
    ]
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10, "sidB": 20, "sidC": 30}, rules=_rules(),
        triage_rows=[], benchmark_lines={20}, annotations=annotations, require_rubric=True,
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidC"}
    assert manifest["excluded_counts"]["rubric_route_gate"] == 2
    reasons = " | ".join(r["reject_reason"] for r in manifest["rubric_rejections"])
    assert "review_only" in reasons and "benchmark" in reasons
    assert manifest["items"][0]["review_only"] is True


def test_curate_allows_annotated_review_only_micro_arc_from_review_triage():
    pool = [_example("sidR", "Review change")]
    triage = [{"line": 10, "disposition": "exclude_review_only_unless_micro_arc"}]
    annotations = [_annotation(0, ["B37.review"], "B37", review_only=True)]
    curated, manifest = curate_pool(
        pool, input_lines={"sidR": 10}, rules=_rules(), triage_rows=triage,
        benchmark_lines=set(), annotations=annotations, require_rubric=True,
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidR"}
    assert curated[0]["metadata"]["review_only"] is True
    assert curated[0]["metadata"]["behavior_tags"] == ["B37.review"]
    assert manifest["excluded_counts"].get("triage_exclude_review_only_unless_micro_arc", 0) == 0
    bad_ann = [_annotation(0, ["B37.review"], "B37", review_only=False), _annotation(1, ["B17"], "B17")]
    curated2, manifest2 = curate_pool(
        pool + [_example("sidN", "Normal task")], input_lines={"sidR": 10, "sidN": 20}, rules=_rules(), triage_rows=triage,
        benchmark_lines=set(), annotations=bad_ann, require_rubric=True,
    )
    assert {x["metadata"]["session"] for x in curated2} == {"sidN"}
    assert manifest2["excluded_counts"]["rubric_review_only_required"] == 1
    with pytest.raises(ValueError):
        curate_pool(
            pool + [_example("sidN", "Normal task")], input_lines={"sidR": 10, "sidN": 20},
            rules=_rules(), triage_rows=triage, benchmark_lines=set(),
            annotations=[_annotation(1, ["B17"], "B17")], require_rubric=True,
        )


def test_curate_exports_annotation_template_for_all_eligible_candidates():
    pool = [
        _example("sidMain", "Fix parser A"),
        _example("sidReview", "Review task"),
        _example("sidOrch", "Orchestrate task", tool="Agent"),
        _example("sidBench", "Benchmark task"),
        _example("sidBig", "Too big task", tokens=40000),
    ]
    triage = [{"line": 20, "disposition": "exclude_review_only_unless_micro_arc"}]
    template: list[dict] = []
    curated, manifest = curate_pool(
        pool,
        input_lines={"sidMain": 10, "sidReview": 20, "sidOrch": 30, "sidBench": 40, "sidBig": 50},
        rules=_rules(), triage_rows=triage, benchmark_lines={40}, annotation_template_out=template,
    )
    assert {row["session"] for row in template} == {"sidMain", "sidReview", "sidBench"}
    assert manifest["template_eligible_count"] == 3
    assert all(row["keep"] is None and row["behavior_tags"] == [] and row["primary_behavior"] == ""
               and row["evidence_spans"] == [] for row in template)
    review = next(row for row in template if row["session"] == "sidReview")
    assert review["review_only_triage"] is True and review["review_only"] is True
    assert all(row["session"] != "sidOrch" for row in template)
    assert {x["metadata"]["session"] for x in curated} == {"sidMain", "sidBench"}


def test_curate_review_only_triage_does_not_consume_message_dedup_for_other_candidates():
    pool = [_example("sidReview", "Same task"), _example("sidMain", "Same task")]
    triage = [{"line": 20, "disposition": "exclude_review_only_unless_micro_arc"}]
    curated, manifest = curate_pool(
        pool, input_lines={"sidReview": 20, "sidMain": 10}, rules=_rules(),
        triage_rows=triage, benchmark_lines=set(),
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidMain"}
    assert manifest["excluded_counts"].get("duplicate_messages", 0) == 0
    assert manifest["excluded_counts"]["triage_exclude_review_only_unless_micro_arc"] == 1


def test_curate_template_rows_can_be_completed_for_keep_and_reject():
    pool = [_example("sidA", "Fix parser A"), _example("sidB", "Fix parser B")]
    template: list[dict] = []
    curate_pool(
        pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(), triage_rows=[],
        benchmark_lines=set(), annotation_template_out=template,
    )
    assert all("reject_reason" in row for row in template)
    for row in template:
        if row["pool_index"] == 0:
            row.update({"keep": True, "behavior_tags": ["B17"], "primary_behavior": "B17",
                        "keep_reason": "kept", "evidence_spans": ["msg1"]})
        else:
            row.update({"keep": False, "reject_reason": "not useful"})
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10, "sidB": 20}, rules=_rules(), triage_rows=[],
        benchmark_lines=set(), annotations=template, require_rubric=True,
    )
    assert {x["metadata"]["session"] for x in curated} == {"sidA"}
    assert manifest["excluded_counts"]["rubric_reject"] == 1


def test_curate_template_includes_candidates_dropped_by_session_cap():
    pool = [_example("sidA", "Fix parser A1"), _example("sidA", "Fix parser A2")]
    template: list[dict] = []
    rules = {"examples": {"max_tokens": 32768, "max_examples_per_session": 1}}
    curated, manifest = curate_pool(
        pool, input_lines={"sidA": 10}, rules=rules, triage_rows=[],
        benchmark_lines=set(), annotation_template_out=template,
    )
    assert len(template) == 2 and manifest["template_eligible_count"] == 2
    assert manifest["selected_count"] == len(curated) == 1
    assert manifest["excluded_counts"]["over_session_limit"] == 1


def test_curate_cli_with_annotations_writes_rubric_fields(tmp_path: Path):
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
    ann = tmp_path / "annotations.jsonl"
    ann.write_text(json.dumps(_annotation(0, ["B17.stop_loss"], "B17")) + "\n", encoding="utf-8")
    template = tmp_path / "annotation_template.jsonl"
    out = tmp_path / "curated"
    assert main(["--pool", str(pool), "--input", str(inp), "--config", str(cfg),
                 "--triage", str(triage), "--benchmark-audit", str(bench), "--annotations", str(ann),
                 "--annotation-template", str(template), "--require-rubric", "--out-dir", str(out)]) == 0
    manifest = json.loads((out / "curation.json").read_text(encoding="utf-8"))
    rows = [json.loads(l) for l in (out / "curated_v5_2.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    template_rows = [json.loads(l) for l in template.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert manifest["rubric_version"] == RUBRIC_VERSION and manifest["rubric"]["enforced"] is True
    assert len(rows) == 1 and rows[0]["metadata"]["behavior_tags"] == ["B17.stop_loss"]
    assert rows[0]["metadata"]["primary_behavior"] == "B17"
    assert len(template_rows) == 1 and template_rows[0]["keep"] is None
    assert manifest["template_eligible_count"] == 1
