"""Rubric v1.13: B44 delegation parent, extension clauses, route and role gates."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from scripts.v5_distill import rubric_v1_13 as rub


def test_rubric_v1_13_constants_document_and_floor():
    assert rub.RUBRIC_VERSION == "coder-behavior-rubric-v1.13-2026-12-30"
    assert len(rub.PARENT_BEHAVIORS) == 44
    assert rub.PARENT_BEHAVIORS[-1] == "B44"
    assert set(rub.B44_EXTENSIONS) == {
        "B44.brief", "B44.delegate", "B44.handback", "B44.integrate", "B44.stop",
    }
    assert set(rub.B44_EXTENSIONS) <= set(rub.EXTENSION_BEHAVIORS)
    assert len(rub.EXTENSION_BEHAVIORS) == 70
    assert "B44" in rub.BEHAVIOR_TAGS and "B44.brief" in rub.BEHAVIOR_TAGS
    assert rub.RUBRIC_COVERAGE_FLOORS["B44"] == 12
    assert rub.RUBRIC_COVERAGE_FLOORS["B1"] == 15
    assert rub.RUBRIC_COVERAGE_FLOORS["B43"] == 8
    doc = rub.load_rubric_document()
    assert doc["version"] == rub.RUBRIC_VERSION
    assert doc["path"].endswith("2026-12-30-coder-behavior-target-audit-v1.13.md")
    assert len(doc["sha256"]) == 64
    assert doc["sha256"] == hashlib.sha256(Path(doc["path"]).read_bytes()).hexdigest()


def test_rubric_v1_13_document_publishes_b44_contract_and_extensions():
    doc = Path(rub.RUBRIC_DOCUMENT).read_text(encoding="utf-8")
    assert "**Rubric ID:** `coder-behavior-rubric-v1.13-2026-12-30`" in doc
    section = doc.split("## 2. B44 extension clauses", 1)[1].split("## 3.", 1)[0]
    documented = set(re.findall(r"^\| `(B44\.[a-z0-9_]+)` \|", section, re.M))
    assert documented == set(rub.B44_EXTENSIONS)
    assert "role_lane" in doc or "role lane" in doc.lower()
    assert "worker_handback" in doc and "main_agent" in doc


def test_rubric_v1_13_tags_primary_validation_and_coverage():
    assert rub.normalize_behavior_tags(["B44.handback", " B44 ", "B44.brief"]) == [
        "B44", "B44.brief", "B44.handback",
    ]
    assert rub.validate_primary_behavior("B44", ["B44.integrate", "B13"]) == "B44"
    assert rub.parent_behavior("B44.delegate") == "B44"
    with pytest.raises(ValueError):
        rub.validate_primary_behavior("B43", ["B44.brief"])
    with pytest.raises(ValueError):
        rub.normalize_behavior_tags(["B44.unknown"])
    with pytest.raises(ValueError):
        rub.normalize_behavior_tags([])
    coverage = rub.behavior_coverage([["B44", "B44.brief"], ["B44.integrate"]])
    assert coverage["by_parent"]["B44"] == 2
    assert coverage["shortfalls"]["B44"] == {"floor": 12, "selected": 2, "shortfall": 10}


def test_rubric_v1_13_b44_rejects_benchmark_review_only_and_worker_lanes():
    assert rub.route_violation(
        ["B44", "B44.brief"], source_kind="real_project", role_lane="main_agent",
    ) is None
    assert rub.route_violation(
        ["B44", "B44.brief"], source_kind="benchmark", role_lane="main_agent",
    )
    assert rub.route_violation(
        ["B44"], source_kind="real_project", review_only=True, role_lane="main_agent",
    )
    for lane in ("worker_handback", "worker_brief", "worker_area", "review_only_worker", "unknown"):
        assert rub.route_violation(
            ["B44", "B44.handback"], source_kind="real_project", role_lane=lane,
        ), lane
        assert rub.validate_role_lane(["B44"], lane), lane
    assert rub.validate_role_lane(["B13", "B32"], "worker_handback") is None
    assert rub.validate_role_lane(["B44"], None)
    assert rub.route_violation(["B17.stop_loss"], source_kind="real_project") is None
    assert rub.route_violation(["B36"], source_kind="benchmark")
    assert rub.route_violation(["B44"], source_kind="benchmark", role_lane="main_agent")


def test_rubric_v1_13_keeps_v1_12_baseline_immutable():
    v12 = (Path(rub.__file__).with_name("rubric_v1_12.py")).read_text(encoding="utf-8")
    assert "coder-behavior-rubric-v1.12-2026-12-30" in v12
    assert "B44" not in v12
