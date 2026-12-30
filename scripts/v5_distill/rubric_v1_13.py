"""Frozen raw-selection rubric v1.13 helpers (adds B44 and its role gate).

The v1.13 addendum is the source of truth for the B44 parent, its five
extension clauses, the main-agent role gate and the B44 floor. B1-B43 retain
the v1.12 evidence rules and floors; this module is fail-closed on unknown tags.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

RUBRIC_VERSION = "coder-behavior-rubric-v1.13-2026-12-30"
RUBRIC_DOCUMENT = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "research"
    / "2026-12-30-coder-behavior-target-audit-v1.13.md"
)

PARENT_BEHAVIORS: tuple[str, ...] = tuple(f"B{i}" for i in range(1, 45))
B44_EXTENSIONS: tuple[str, ...] = (
    "B44.brief",
    "B44.delegate",
    "B44.handback",
    "B44.integrate",
    "B44.stop",
)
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
    *B44_EXTENSIONS,
)
BEHAVIOR_TAGS = frozenset((*PARENT_BEHAVIORS, *EXTENSION_BEHAVIORS))

# Lower bounds from plan §3.4 / audit §6.4. A shortfall is recorded, never padded.
# B1-B43 are carried forward unchanged from v1.12; B44 is the v1.13 floor.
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
    "B44": 12,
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
    "B26", "B27", "B28", "B29", "B30", "B31", "B34", "B35", "B36", "B37", "B39", "B44",
})
BENCHMARK_FORBIDDEN_TAGS = frozenset({
    "B38.local_docs", "B21.compact", "B40.resource", "B41.verify_ops",
})

# B44 is a main-agent behavior. Worker handbacks, worker briefs and review-only
# workers are separate lanes; they stay labelled but cannot carry B44.
VALID_ROLE_LANES = frozenset({
    "main_agent", "worker_handback", "worker_brief", "worker_area",
    "review_only_worker", "unknown",
})
B44_ALLOWED_ROLE_LANES = frozenset({"main_agent"})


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
        raise ValueError(f"behavior_tags not in frozen rubric v1.13: {', '.join(unknown)}")
    return cleaned


def validate_primary_behavior(primary: str, tags: Iterable[str]) -> str:
    """Require one valid parent target covered by the example's tags."""
    if not isinstance(primary, str) or primary not in PARENT_BEHAVIORS:
        raise ValueError(f"primary_behavior must be one of B1-B44: {primary!r}")
    parents = {parent_behavior(tag) for tag in tags}
    if primary not in parents:
        raise ValueError(f"primary_behavior {primary} is not covered by behavior_tags {sorted(tags)}")
    return primary


def validate_role_lane(tags: Iterable[str], role_lane: str | None) -> str | None:
    """Return a reason when B44 tags are used outside the main-agent lane."""
    tags = list(tags)
    if not any(parent_behavior(tag) == "B44" for tag in tags):
        return None
    lane = "" if role_lane is None else str(role_lane).strip()
    if lane not in B44_ALLOWED_ROLE_LANES:
        return (
            "B44 is main-agent only; worker/review/unknown lanes cannot carry B44 "
            f"(role_lane={role_lane!r}, allowed={sorted(B44_ALLOWED_ROLE_LANES)})"
        )
    return None


def route_violation(
    tags: Iterable[str],
    *,
    source_kind: str = "real_project",
    review_only: bool = False,
    role_lane: str | None = "main_agent",
) -> str | None:
    """Return a reason when the rubric source/review/role lane forbids these tags."""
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
    role_error = validate_role_lane(tags, role_lane)
    if role_error:
        return role_error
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
