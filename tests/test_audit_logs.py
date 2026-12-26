import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
import yaml
import zstandard as zstd

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "configs" / "filter_rules.yaml"
SCRIPT_PATH = REPO_ROOT / "scripts" / "01_audit_logs.py"


def load_audit_module():
    spec = importlib.util.spec_from_file_location("audit_logs", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None, f"Missing {SCRIPT_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_filter_rules_excludes_deepseek_and_glm_without_flat_thinking_cap():
    assert CONFIG_PATH.exists(), "configs/filter_rules.yaml must exist"
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    excluded_patterns = [p.lower() for p in rules["global_model_denylist"]]
    assert any("deepseek" in p for p in excluded_patterns)
    assert any("glm" in p for p in excluded_patterns)

    # No blunt flat length cap on thinking — planning can be long if progressive
    rq = rules["reasoning_quality"]
    assert rq.get("max_thinking_chars") is None
    assert rq["max_self_check_markers_per_1k_chars"] > 0
    assert 0 < rq["min_unique_4gram_ratio"] < 1

    # Thai prose source policy: natural Thai ONLY from Gemini 4 (logged antigravity sessions, or generated Gemini Enterprise prose)
    lp = rules["language_policy"]
    assert lp["thai_prose_allowed_sources"] == ["antigravity", "gemini_enterprise"]
    for src in ("claude", "codex", "opencode"):
        assert src in lp["drop_thai_prose_from_sources"]
    assert lp["cjk_leakage"]["reject_in_non_chinese_prompts"] is True

    # Gemini Enterprise generated prose is its own source; only Gemini 4 family models are allowed and weighted like antigravity.
    ge = rules["sources"]["gemini_enterprise"]
    assert ge["model_weights"]["gemini-4-neon-*"] == 1.5
    assert ge["model_weights"]["gemini-4-argon-*"] == 1.5
    assert ge["model_weights"]["gemini-4-carbon-*"] == 1.0
    assert ge["model_weights"]["gemini-4-hydrogen-*"] == 0.6


def test_model_allowlist_and_denylist():
    mod = load_audit_module()
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    # Allowed teachers
    assert mod.is_model_allowed("antigravity", "gemini-4-neon-medium", rules) is True
    assert mod.is_model_allowed("antigravity", "gemini-helium-high", rules) is True
    assert mod.is_model_allowed("antigravity", "gemini-4-hydrogen-tiered-xhigh", rules) is True
    assert mod.is_model_allowed("claude", "claude-fable-5-2", rules) is True
    assert mod.is_model_allowed("claude", "claude-opus-5-6", rules) is True
    assert mod.is_model_allowed("claude", "claude-opus-5-5", rules) is True
    # GPT (codex / opencode) excluded as of 2026-12-25 (100% Claude + Gemini 4)
    assert mod.is_model_allowed("codex", "gpt-6.1-sol", rules) is False
    assert mod.is_model_allowed("opencode", "gpt-5.6-luna", rules) is False
    assert mod.is_model_allowed("opencode", "gpt-5.6-sol", rules) is False
    assert mod.is_model_allowed("gemini_enterprise", "gemini-4-neon-enterprise", rules) is True
    assert mod.is_model_allowed("gemini_enterprise", "gemini-4-carbon-enterprise", rules) is True
    assert mod.is_model_allowed("gemini_enterprise", "gemini-3-pro", rules) is False
    assert mod.is_model_allowed("gemini_enterprise", "gemini-2.5-pro", rules) is False

    # Gemini 4 family tier priority: Neon (primary) > Helium (secondary) > Hydrogen (lowest)
    ag_weights = rules["sources"]["antigravity"]["model_weights"]
    assert ag_weights["gemini-4-neon-*"] > ag_weights["gemini-helium-*"] > ag_weights["gemini-4-hydrogen-*"]
    assert ag_weights["gemini-4-neon-*"] > ag_weights["gemini-4-helium-*"] > ag_weights["gemini-4-hydrogen-*"]

    # Excluded models (DeepSeek, GLM, Qwen3.8, pre-Gemini-4, free/experimental)
    assert mod.is_model_allowed("antigravity", "gemini-3-pro", rules) is False
    assert mod.is_model_allowed("antigravity", "gemini-2.5-pro", rules) is False
    assert mod.is_model_allowed("opencode", "deepseek-v4.1-flash", rules) is False
    assert mod.is_model_allowed("opencode", "deepseek-v4-pro", rules) is False
    assert mod.is_model_allowed("opencode", "glm-5.3-flash", rules) is False
    assert mod.is_model_allowed("opencode", "qwen3.8-27b-fp8", rules) is False
    assert mod.is_model_allowed("opencode", "space-bunny-free", rules) is False
    assert mod.is_model_allowed("claude", "<synthetic>", rules) is False


def test_thinking_quality_keeps_long_progressive_plan_and_flags_loop():
    mod = load_audit_module()
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    # Long, structured, progressive planning text (> 2,500 chars) should NOT be flagged
    long_plan = "\n".join(
        f"Step {i}: design module_{i} to handle stage_{i} schema validation, "
        f"edge case handling for input_{i}, and integration contract with service_{i + 1}."
        for i in range(1, 35)
    )
    assert len(long_plan) > 2500
    plan_res = mod.analyze_thinking_quality(long_plan, rules)
    assert plan_res["is_redundant_loop"] is False

    # One or two self-check words in a short thought are not a loop (#72); three are
    thought = "The build ran slower than usual, so the verify step may have read a folder that was still being written. " * 2 + (
        "I will run it on its own, check the time stamp of the bundle, and only then start the browser test on the fresh output. ")
    assert 300 <= len(thought) < 400
    assert mod.analyze_thinking_quality(thought + "Actually, wait.", rules)["is_redundant_loop"] is False
    assert mod.analyze_thinking_quality(thought + "Actually, wait. Wait.", rules)["is_redundant_loop"] is True

    # Repetitive self-check loop text SHOULD be flagged
    loop_text = (
        "Wait, let me double-check this line. Actually, hold on, let me check again. "
        "The correct word is X. Wait, let me re-check: the correct word is X. "
        "Actually, hold on, let me double-check again: the correct word is X. "
    ) * 6
    loop_res = mod.analyze_thinking_quality(loop_text, rules)
    assert loop_res["is_redundant_loop"] is True
    assert loop_res["self_check_hits"] >= 10


def test_redundant_tool_call_detector():
    mod = load_audit_module()
    calls = [
        ("read_file", '{"path": "a.py"}'),
        ("read_file", '{"path": "a.py"}'),  # redundant repeat
        ("edit_file", '{"path": "a.py", "old": "x", "new": "y"}'),
        ("read_file", '{"path": "a.py"}'),  # valid re-read after edit
    ]
    assert mod.count_redundant_tool_calls(calls) == 1


def test_audit_claude_file(tmp_path: Path):
    mod = load_audit_module()
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    fp = tmp_path / "session.jsonl"
    records = [
        {
            "type": "assistant",
            "message": {
                "model": "claude-opus-5-5",
                "content": [
                    {"type": "thinking", "thinking": "Inspect config before editing."},
                    {"type": "tool_use", "name": "Read", "input": {"file_path": "a.py"}},
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "is_error": True, "content": "File not found"},
                ]
            },
        },
        {
            "type": "assistant",
            "message": {
                "model": "claude-opus-5-5",
                "content": [
                    {"type": "thinking", "thinking": ""},
                    {"type": "tool_use", "name": "Write", "input": {"file_path": "a.py"}},
                ],
            },
        },
    ]
    fp.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")

    res = mod.audit_claude_file(fp, rules)
    assert res["allowed_turns"] == 2
    assert res["tool_calls"] == 2
    assert res["tool_errors"] == 1
    assert res["has_recovery"] is True
    assert res["thinking_with_text"] == 1
    assert res["thinking_empty"] == 1


def test_audit_antigravity_file(tmp_path: Path):
    mod = load_audit_module()
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    fp = tmp_path / "transcript_full.jsonl"
    records = [
        {"type": "USER_INPUT", "content": "Check repo"},
        {
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-medium",
            "thinking": "Read README and run git status in parallel.",
            "tool_calls": [
                {"name": "read_file", "arguments": {"Path": "README.md"}},
                {"name": "run_command", "arguments": {"CommandLine": "git status"}},
            ],
        },
    ]
    fp.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")

    res = mod.audit_antigravity_file(fp, rules)
    assert res["allowed_turns"] == 1
    assert res["tool_calls"] == 2
    assert res["thinking_with_text"] == 1
    assert res["redundant_loop_turns"] == 0


def test_audit_codex_zst_file(tmp_path: Path):
    mod = load_audit_module()
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    rules["global_model_denylist"] = [p for p in rules["global_model_denylist"] if p != "gpt-*"]
    rules["sources"]["codex"]["enabled"] = True
    rules["sources"]["codex"]["model_allowlist"] = ["gpt-6*"]
    fp = tmp_path / "rollout.jsonl.zst"
    records = [
        {"type": "turn_context", "payload": {"model": "gpt-6.1-sol"}},
        {
            "type": "response_item",
            "payload": {"type": "reasoning", "encrypted_content": "abc", "summary": []},
        },
        {
            "type": "response_item",
            "payload": {"type": "custom_tool_call", "name": "exec", "input": "pytest"},
        },
    ]
    raw = ("\n".join(json.dumps(r) for r in records) + "\n").encode("utf-8")
    fp.write_bytes(zstd.ZstdCompressor().compress(raw))

    res = mod.audit_codex_file(fp, rules)
    assert res["allowed_turns"] == 1
    assert res["tool_calls"] == 1
    assert res["thinking_empty"] == 1


def test_audit_opencode_db_filters_deepseek_and_glm(tmp_path: Path):
    mod = load_audit_module()
    rules = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    rules["global_model_denylist"] = [p for p in rules["global_model_denylist"] if p != "gpt-*"]
    rules["sources"]["opencode"]["enabled"] = True
    rules["sources"]["opencode"]["model_allowlist"] = ["gpt-5.6-luna", "gpt-5.6-sol"]
    db = tmp_path / "opencode.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE message (id TEXT, session_id TEXT, data TEXT)")
    con.execute("CREATE TABLE part (id TEXT, message_id TEXT, session_id TEXT, data TEXT)")
    con.execute(
        "INSERT INTO message VALUES (?, ?, ?)",
        ("m1", "s1", json.dumps({"role": "assistant", "modelID": "deepseek-v4.1-flash"})),
    )
    con.execute(
        "INSERT INTO message VALUES (?, ?, ?)",
        ("m2", "s1", json.dumps({"role": "assistant", "modelID": "glm-5.3-flash"})),
    )
    con.execute(
        "INSERT INTO message VALUES (?, ?, ?)",
        ("m3", "s2", json.dumps({"role": "assistant", "modelID": "gpt-5.6-luna"})),
    )
    con.execute(
        "INSERT INTO part VALUES (?, ?, ?, ?)",
        ("p1", "m1", "s1", json.dumps({"type": "tool", "state": {"status": "completed"}})),
    )
    con.execute(
        "INSERT INTO part VALUES (?, ?, ?, ?)",
        ("p2", "m2", "s1", json.dumps({"type": "tool", "state": {"status": "completed"}})),
    )
    con.execute(
        "INSERT INTO part VALUES (?, ?, ?, ?)",
        ("p3", "m3", "s2", json.dumps({"type": "reasoning", "text": "Inspect file and patch."})),
    )
    con.execute(
        "INSERT INTO part VALUES (?, ?, ?, ?)",
        ("p4", "m3", "s2", json.dumps({"type": "tool", "state": {"status": "completed"}})),
    )
    con.commit()
    con.close()

    res = mod.audit_opencode_db(db, rules)
    assert res["allowed_turns"] == 1
    assert res["excluded_turns"] == 2
    assert res["tool_calls"] == 1
    assert res["thinking_with_text"] == 1
