"""Frozen raw-selection rubric v1.12 helpers.

The audit report is the source of truth for the version, tag set and floors; these
constants make deterministic selection/audit code fail closed instead of silently
accepting tags outside the frozen rubric.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

RUBRIC_VERSION = "coder-behavior-rubric-v1.12-2026-12-30"
RUBRIC_DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "research" / "2026-12-30-coder-behavior-target-audit.md"

PARENT_BEHAVIORS: tuple[str, ...] = tuple(f"B{i}" for i in range(1, 44))
EXTENSION_BEHAVIORS: tuple[str, ...] = (
    "B4.failfast",
    "B16.redgreen",
    "B20.oracle",
    "B20.integrity",
    "B15.state",
    "B6.3d",
    "B6.assets",
    "B12.tokens",
    "B7.retract",
    "B17.stop_loss",
    "B24.delta",
    "B24.minimal",
    "B10.default",
    "B11.cli",
    "B10.yagni",
    "B15.retry",
    "B8.reversible",
    "B5.ci",
    "B10.deps",
    "B22.clean",
    "B36.worktree",
    "B36.commit",
    "B36.push_pr",
    "B36.issue",
    "B37.checks",
    "B37.review",
    "B37.merge_ready",
    "B38.local_docs",
    "B38.external_docs",
    "B38.version_check",
    "B38.cite",
    "B38.ask_or_stop",
    "B28.risk_stop",
    "B32.pushback",
    "B21.compact",
    "B11.longctx",
    "B14.guard",
    "B40.resource",
    "B4.targeted",
    "B6.depth",
    "B20.boundary",
    "B23.micro",
    "B23.user",
    "B10.maint",
    "B15.edge",
    "B19.perf",
    "B41.nfr",
    "B41.constraints",
    "B41.tradeoff",
    "B41.verify_ops",
    "B42.map",
    "B42.trace",
    "B42.select",
    "B42.tradeoff",
    "B43.decompose",
    "B43.unknowns",
    "B43.research",
    "B43.plan",
    "B43.verify",
    "B43.identify",
    "B43.scope",
    "B43.detail",
    "B43.curate",
    "B43.visual_refs",
    "B43.surface_detail",
)
BEHAVIOR_TAGS = frozenset((*PARENT_BEHAVIORS, *EXTENSION_BEHAVIORS))

# Lower bounds from plan §3.4 / audit §6.4. A shortfall is recorded, never padded.
RUBRIC_COVERAGE_FLOORS: dict[str, int] = {
    **{f"B{i}": 15 for i in range(1, 13)},
    **{f"B{i}": 12 for i in range(13, 44)},
    "B34": 6,
    "B35": 6,
    "B37": 8,
    "B38": 12,
    "B39": 8,
    "B40": 12,
    "B41": 8,
    "B42": 8,
    "B43": 8,
    "B5.ci": 6,
    "B10.deps": 6,
    "B38.external_docs": 8,
}

# Review-only workers may contribute labelled micro-arcs only; they never own
# main-agent commit/push/merge or other main-behavior lanes (§6.2).
REVIEW_ONLY_ALLOWED = frozenset({
    "B26", "B27", "B29", "B31", "B34", "B35", "B36.issue", "B37.review", "B37.checks",
})

# Benchmark logs are training data only where the target routing allows it.
BENCHMARK_FORBIDDEN_PARENTS = frozenset({
    "B26", "B27", "B28", "B29", "B30", "B31", "B34", "B35", "B36", "B37", "B39",
})
BENCHMARK_FORBIDDEN_TAGS = frozenset({
    "B38.local_docs", "B21.compact", "B40.resource", "B41.verify_ops",
})


def parent_behavior(tag: str) -> str:
    """Return the B parent id for a parent or extension tag."""
    return tag.split(".", 1)[0]


def normalize_behavior_tags(tags: Iterable[str]) -> list[str]:
    """Validate, dedupe and deterministically sort rubric behavior tags."""
    if tags is None or isinstance(tags, (str, bytes)):
        raise ValueError("behavior_tags must be a list of rubric tags")
    cleaned = sorted({str(t).strip() for t in tags if str(t).strip()})
    if not cleaned:
        raise ValueError("behavior_tags must not be empty")
    unknown = [tag for tag in cleaned if tag not in BEHAVIOR_TAGS]
    if unknown:
        raise ValueError(f"behavior_tags not in frozen rubric v1.12: {', '.join(unknown)}")
    return cleaned


def validate_primary_behavior(primary: str, tags: Iterable[str]) -> str:
    """Require one valid parent target covered by the example's tags."""
    if not isinstance(primary, str) or primary not in PARENT_BEHAVIORS:
        raise ValueError(f"primary_behavior must be one of B1-B43: {primary!r}")
    parents = {parent_behavior(tag) for tag in tags}
    if primary not in parents:
        raise ValueError(f"primary_behavior {primary} is not covered by behavior_tags {sorted(tags)}")
    return primary


def route_violation(
    tags: Iterable[str],
    *,
    source_kind: str = "real_project",
    review_only: bool = False,
) -> str | None:
    """Return a reason when the rubric source/review lane forbids these tags."""
    tags = list(tags)
    if review_only:
        disallowed = sorted(tag for tag in tags if tag not in REVIEW_ONLY_ALLOWED)
        if disallowed:
            return (
                "review_only micro-arc permits only labelled review tags "
                f"{sorted(REVIEW_ONLY_ALLOWED)}; got {disallowed}"
            )
    if str(source_kind).strip().lower() == "benchmark":
        bad = sorted({
            tag for tag in tags
            if parent_behavior(tag) in BENCHMARK_FORBIDDEN_PARENTS or tag in BENCHMARK_FORBIDDEN_TAGS
        })
        if bad:
            return f"benchmark source is not allowed for rubric tags: {bad}"
    return None


def load_rubric_document(path: Path | str | None = None) -> dict[str, str]:
    """Verify the frozen rubric id in the document and return its fingerprint."""
    rubric_path = Path(path) if path is not None else RUBRIC_DOCUMENT
    repo_root = Path(__file__).resolve().parents[2]
    text = rubric_path.read_text(encoding="utf-8")
    found = re.search(r"\*\*Rubric ID:\*\*\s*`([^`]+)`", text)
    if not found:
        raise ValueError(f"rubric document has no Rubric ID: {rubric_path}")
    version = found.group(1).strip()
    if version != RUBRIC_VERSION:
        raise ValueError(
            f"rubric document is {version!r}; this pipeline requires {RUBRIC_VERSION!r}"
        )
    try:
        display_path = rubric_path.resolve().relative_to(repo_root).as_posix()
    except ValueError:
        display_path = rubric_path.name
    return {
        "version": version,
        "path": display_path,
        "sha256": hashlib.sha256(rubric_path.read_bytes()).hexdigest(),
    }


def behavior_coverage(
    tags_per_example: Iterable[Iterable[str]],
    *,
    floors: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Count examples per tag/parent and report floor shortfalls (no padding)."""
    tag_counts: Counter[str] = Counter()
    parent_counts: Counter[str] = Counter()
    for tags in tags_per_example:
        normalized = list(tags)
        for tag in set(normalized):
            tag_counts[tag] += 1
        for parent in {parent_behavior(tag) for tag in normalized}:
            parent_counts[parent] += 1
    floor_map = dict(RUBRIC_COVERAGE_FLOORS if floors is None else floors)
    shortfalls: dict[str, dict[str, int]] = {}
    for tag, floor in sorted(floor_map.items()):
        count = tag_counts[tag] if "." in tag else parent_counts[tag]
        if count < floor:
            shortfalls[tag] = {"floor": floor, "selected": count, "shortfall": floor - count}
    return {
        "by_tag": dict(sorted(tag_counts.items())),
        "by_parent": dict(sorted(parent_counts.items())),
        "shortfalls": shortfalls,
    }
