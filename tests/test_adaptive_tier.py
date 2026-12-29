"""Deterministic Adaptive Thinking Tier annotator tests (policy 2026-12-29)."""
from __future__ import annotations

import copy

import pytest

from scripts.v5_distill.adaptive_tier import (
    annotate_example,
    detect_benchmark_pack,
    label_turns,
)
from scripts.v5_distill.extractor import is_benchmark_messages


def _tool_turn(i: int, name: str, args: dict) -> dict:
    return {
        "role": "assistant",
        "reasoning_content": "I will act.",
        "content": "",
        "train": True,
        "tool_calls": [{
            "id": f"c{i}",
            "type": "function",
            "function": {"name": name, "arguments": args},
        }],
    }


def _tool_result(i: int, content: str = "ok") -> dict:
    return {"role": "tool", "tool_call_id": f"c{i}", "content": content}


def _final(content: str = "The work is complete and verified.") -> dict:
    return {"role": "assistant", "reasoning_content": "The result is verified.", "content": content, "train": True}


@pytest.mark.parametrize(
    ("prompt", "model", "pack", "family", "quota", "effort", "evidence", "tier"),
    [
        (
            r"Build a multi-file Vite + React + TypeScript + Tailwind CSS app inside `<REPO>/Opus 5.6\Frontend-Benchmark\o03 - Industrial Audio Hardware Product Configurator`.",
            "claude-opus-5-6", "Frontend-Benchmark", "taste_frontend_3d", "taste_frontend_3d",
            "high", "path:Frontend-Benchmark:o03", "T3",
        ),
        (
            r"Build a multi-file Vite + React + TypeScript + Tailwind CSS developer documentation and interactive API reference portal inside `<REPO>/Opus 5.6\Frontend-Benchmark\o17 - React + Tailwind Developer Documentation & API Reference Portal`.",
            "claude-opus-5-6", "Frontend-Benchmark", "taste_frontend_3d", "taste_frontend_3d",
            "xhigh", "path:Frontend-Benchmark:o17", "T3",
        ),
        (
            r"Create a web app to catalog and explore a personal vinyl record collection inside `<REPO>/Opus 5.6\Underspecified-Benchmark\u16 - Tactile Vinyl Record Collection App`. Go all out.",
            "claude-opus-5-6", "Underspecified-Benchmark", "taste_frontend_3d", "taste_frontend_3d",
            "xhigh", "path:Underspecified-Benchmark", "T3",
        ),
        (
            r"Build a landing page for a music streaming service inside `<REPO>/Opus 5.6\Awwwards-Benchmark\a06 - FREQUENCY`.",
            "claude-opus-5-6", "Awwwards-Benchmark", "taste_frontend_3d", "taste_frontend_3d",
            "xhigh", "path:Awwwards-Benchmark", "T3",
        ),
        (
            r"Read `problems.jsonl` in `<REPO>/Opus 5.6\Reasoning-Benchmark\r05 - Problems r049-r060` (12 standalone math and logic problems). Solve each problem carefully and write the solutions to `answers.jsonl`.",
            "claude-opus-5-6", "Reasoning-Benchmark", "other_weak_area", "swe_behavior",
            "unknown", "unknown", "T2",
        ),
        (
            r"In `<REPO>/Fable 5.2\Benchmark\f05 - Python 5-Field Cron Expression Parser`, implement the parser.",
            "claude-fable-5-2", "Fable 5.2 Benchmark", "swe_deep_codebase", "swe_behavior",
            "high", "policy:fable-5-2-high", "T2",
        ),
        (
            r"Create a self-contained single-file HTML/JS interactive 2D falling-sand physics sandbox in `<REPO>/Fable 5.2\Benchmark\f01 - 2D Falling-Sand & Fluid Physics Sandbox\index.html`.",
            "claude-fable-5-2", "Fable 5.2 Benchmark", "taste_frontend_3d", "taste_frontend_3d",
            "high", "policy:fable-5-2-high", "T2",
        ),
        (
            "Redesign the landing page in index.html with responsive layout and typography for the product team.",
            "claude-opus-5-6", None, "taste_frontend_3d", "taste_frontend_3d",
            "unknown", "unknown", "T3",
        ),
        (
            "Fix the parser bug in src/parser.py and run the focused tests.",
            "claude-opus-5-5", None, "swe_deep_codebase", "swe_behavior",
            "unknown", "unknown", "T2",
        ),
    ],
)
def test_annotate_example_pack_effort_family_mapping(
    prompt: str, model: str, pack: str | None, family: str, quota: str, effort: str, evidence: str, tier: str,
):
    example = {
        "messages": [{"role": "user", "content": prompt}, _final()],
        "metadata": {"session": "sid", "model": model, "slice": "tool"},
    }
    out = annotate_example(example)
    meta = out["metadata"]
    assert meta["benchmark_pack"] == pack
    assert meta["task_family"] == family
    assert meta["primary_quota_group"] == quota
    assert meta["effort"] == effort
    assert meta["effort_evidence"] == evidence
    assert meta["source_kind"] == ("benchmark" if pack else "real_project")
    assert meta["task_tier"] == tier
    assert meta["tier_phase"] == "initial_plan"


def test_label_turns_planning_escalation_and_de_escalation():
    messages = [
        {"role": "user", "content": "Refactor the multi-file architecture and migrate the system across modules."},
        {"role": "assistant", "reasoning_content": "I will plan first.", "content": "First I will map dependencies.", "train": True},
        _tool_turn(1, "Read", {"file_path": "src/a.py"}),
        _tool_result(1, "Traceback (most recent call last):\nRuntimeError: boom"),
        _tool_turn(2, "Edit", {"file_path": "src/a.py", "old_string": "a", "new_string": "b"}),
        _tool_result(2),
    ]
    labels = [(t["message_index"], t["task_tier"], t["tier_phase"], t["tier_transition"]) for t in label_turns(messages)]
    assert labels == [
        (1, "T3", "initial_plan", "none"),
        (2, "T1", "execute", "de-escalate"),
        (4, "T3", "recover", "escalate"),
    ]

    messages = [
        {"role": "user", "content": "Fix the parser bug in src/parser.py and run the focused tests."},
        _tool_turn(1, "Read", {"file_path": "src/parser.py"}),
        _tool_result(1, "Traceback (most recent call last):\nValueError: bad token"),
        _tool_turn(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}),
        _tool_result(2),
        _final(),
    ]
    labels = [(t["message_index"], t["task_tier"], t["tier_phase"], t["tier_transition"]) for t in label_turns(messages)]
    assert labels == [
        (1, "T1", "execute", "none"),
        (3, "T2", "recover", "escalate"),
        (5, "T1", "execute", "de-escalate"),
    ]


def test_verify_command_turn_is_t2_and_t0_direct_is_t0():
    messages = [
        {"role": "user", "content": "Fix the parser bug in src/parser.py and run the focused tests."},
        _tool_turn(1, "Read", {"file_path": "src/parser.py"}),
        _tool_result(1),
        _tool_turn(2, "Bash", {"command": "pytest -q"}),
        _tool_result(2),
        _final(),
    ]
    labels = [(t["message_index"], t["task_tier"], t["tier_phase"], t["tier_transition"]) for t in label_turns(messages)]
    assert labels == [
        (1, "T1", "execute", "none"),
        (3, "T2", "execute", "escalate"),
        (5, "T1", "execute", "de-escalate"),
    ]

    direct = [
        {"role": "user", "content": "สวัสดี"},
        {"role": "assistant", "reasoning_content": "", "content": "สวัสดีครับ", "train": True},
    ]
    assert label_turns(direct) == [{
        "message_index": 1, "train": True, "task_tier": "T0",
        "tier_phase": "execute", "tier_transition": "none",
    }]


def test_shell_mutation_is_t2_and_planning_only_t2_first_turn_is_initial_plan():
    shell = [
        {"role": "user", "content": "Update the parser file in src/parser.py."},
        _tool_turn(1, "Bash", {"command": "sed -i 's/a/b/' src/parser.py"}),
        _tool_result(1),
    ]
    assert label_turns(shell)[0]["task_tier"] == "T2"
    assert label_turns(shell)[0]["tier_phase"] == "execute"

    planning = [
        {"role": "user", "content": "Fix the parser bug in src/parser.py."},
        {"role": "assistant", "reasoning_content": "I will inspect first.", "content": "", "train": True},
    ]
    labels = label_turns(planning)
    assert labels[0]["task_tier"] == "T2" and labels[0]["tier_phase"] == "initial_plan"


def test_t3_task_first_routine_read_is_initial_plan_but_tier_remains_t1():
    messages = [
        {"role": "user", "content": "Refactor the multi-file architecture and migrate the system across modules."},
        _tool_turn(1, "Read", {"file_path": "src/a.py"}),
        _tool_result(1),
        _tool_turn(2, "Edit", {"file_path": "src/a.py", "old_string": "a", "new_string": "b"}),
        _tool_result(2),
    ]
    labels = [(t["message_index"], t["task_tier"], t["tier_phase"], t["tier_transition"]) for t in label_turns(messages)]
    assert labels == [
        (1, "T1", "initial_plan", "none"),
        (3, "T3", "execute", "escalate"),
    ]


def test_model_and_effort_do_not_change_tier_labels():
    messages = [
        {"role": "user", "content": "Fix the parser bug in src/parser.py and run the focused tests."},
        _tool_turn(1, "Read", {"file_path": "src/parser.py"}),
        _tool_result(1, "Traceback (most recent call last):\nValueError: bad token"),
        _tool_turn(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}),
        _tool_result(2),
    ]
    a = annotate_example({"messages": messages, "metadata": {"model": "claude-opus-5-5", "source_effort": "medium"}})
    b = annotate_example({"messages": messages, "metadata": {"model": "claude-fable-5-2", "source_effort": "high"}})
    assert a["metadata"]["tier_turns"] == b["metadata"]["tier_turns"]
    assert a["metadata"]["effort"] == "medium" and b["metadata"]["effort"] == "high"


def test_three_structured_edits_in_one_turn_trigger_t3():
    def call(i: int) -> dict:
        return {
            "id": f"c{i}", "type": "function",
            "function": {"name": "Edit", "arguments": {
                "file_path": f"src/p{i}.py", "old_string": "a", "new_string": "b",
            }},
        }

    messages = [
        {"role": "user", "content": "Update the parser modules."},
        {"role": "assistant", "reasoning_content": "I will edit the three parser modules.",
         "content": "", "train": True, "tool_calls": [call(i) for i in range(1, 4)]},
    ]
    labels = label_turns(messages)
    assert len(labels) == 1
    assert labels[0]["task_tier"] == "T3" and labels[0]["tier_phase"] == "initial_plan"


def test_annotate_example_summary_does_not_mutate_input_or_use_training_effort():
    messages = [
        {"role": "user", "content": "Fix the parser bug in src/parser.py and run the focused tests."},
        _tool_turn(1, "Read", {"file_path": "src/parser.py"}),
        _tool_result(1, "Traceback (most recent call last):\nValueError: bad token"),
        _tool_turn(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}),
        _tool_result(2),
        _final(),
    ]
    example = {
        "messages": messages,
        "metadata": {"session": "sid", "model": "claude-opus-5-5", "effort": "high"},
        "reasoning_effort": "high",
    }
    original = copy.deepcopy(example)
    out = annotate_example(example)
    assert example == original
    meta = out["metadata"]
    assert meta["source_kind"] == "real_project"
    assert meta["effort"] == "unknown"  # reasoning_effort is a training tag, not source effort evidence
    assert (meta["task_tier"], meta["tier_phase"], meta["tier_transition"]) == ("T2", "recover", "escalate")
    assert len(meta["tier_turns"]) == 3


def test_benchmark_detection_ignores_a_late_non_task_folder_mention():
    messages = [
        {"role": "user", "content": "<USER_REQUEST> ทำการ /t4-project-bootstrap </USER_REQUEST>"},
        {"role": "assistant", "content": "Started."},
        {"role": "user", "content": "continue"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "continue 2"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "continue 3"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "continue 4"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": r"Run Fable 5.2\Benchmark\f05 for comparison."},
    ]
    assert detect_benchmark_pack(messages) is None
    assert annotate_example({"messages": messages, "metadata": {"model": "claude-fable-5-2"}})["metadata"]["source_kind"] == "real_project"


def test_probe_reads_first_four_user_messages_not_first_four_messages():
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "assistant", "content": "booting"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
        {"role": "user", "content": r"Build a multi-file Vite + React app inside `<REPO>/Opus 5.6\Frontend-Benchmark\o17 - React + Tailwind Developer Documentation & API Reference Portal`."},
    ]
    assert detect_benchmark_pack(messages) == "Frontend-Benchmark"
    assert is_benchmark_messages(messages)


def test_generic_awwwards_mention_is_not_benchmark_and_swe_context_overrides_taste():
    messages = [{"role": "user", "content": "Compare our landing page benchmark results with Awwwards Benchmark notes."}]
    assert detect_benchmark_pack(messages) is None
    assert not is_benchmark_messages(messages)
    swe_prompt = (
        "You are working in the real repository preactjs/preact checked out at commit abc123. "
        "Investigate and fix the issue with the landing page layout, typography, and CSS."
    )
    out = annotate_example({
        "messages": [{"role": "user", "content": swe_prompt}, _final()],
        "metadata": {"model": "claude-opus-5-6"},
    })
    assert out["metadata"]["task_family"] == "swe_deep_codebase"


def test_upstream_benchmark_metadata_survives_sanitized_prompt():
    messages = [
        {"role": "user", "content": r"Build a multi-file Vite + React app inside `E:/src/workspace\o17 - React + Tailwind Developer Documentation & API Reference Portal`."},
        _final(),
    ]
    example = {
        "messages": messages,
        "metadata": {
            "model": "claude-opus-5-6",
            "source_kind": "benchmark",
            "benchmark_pack": "Frontend-Benchmark",
            "source_effort": "xhigh",
            "effort": "xhigh",
            "effort_evidence": "path:Frontend-Benchmark:o17",
        },
    }
    meta = annotate_example(example)["metadata"]
    assert meta["source_kind"] == "benchmark"
    assert meta["benchmark_pack"] == "Frontend-Benchmark"
    assert meta["task_family"] == "taste_frontend_3d"
    assert meta["effort"] == "xhigh"
    assert meta["effort_evidence"] == "path:Frontend-Benchmark:o17"
