"""TDD tests for Claude Thai thinking export, strict translation validator, and --examples ingest (#27)."""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "05_translate_claude_thinking.py"


def load_mod():
    spec = importlib.util.spec_from_file_location("translate_claude_thinking", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None, f"Missing {SCRIPT_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_extract_claude_thai_thinking_items_keys_by_tool_call_id(tmp_path: Path):
    mod = load_mod()
    inp = tmp_path / "norm.jsonl"
    recs = [
        {
            "metadata": {"source": "claude", "model": "claude-opus-5-6"},
            "messages": [
                {"role": "user", "content": "fix the bug"},
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "ต้องอ่านไฟล์ a.py ก่อนเพื่อดูว่า error เกิดตรงไหน",
                    "tool_calls": [{"id": "toolu_123", "type": "function", "function": {"name": "Read", "arguments": '{"file_path":"a.py"}'}}],
                },
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "Already English thinking, skip.",
                    "tool_calls": [{"id": "toolu_456", "type": "function", "function": {"name": "Read", "arguments": '{"file_path":"b.py"}'}}],
                },
            ],
        },
        {
            "metadata": {"source": "antigravity", "model": "gemini-4-neon-medium"},
            "messages": [
                {
                    "role": "assistant",
                    "content": "",
                    "reasoning_content": "อันนี้จาก Gemini ไม่ต้องแปล",
                    "tool_calls": [{"id": "call_999", "type": "function", "function": {"name": "read_file", "arguments": '{}'}}],
                }
            ],
        },
    ]
    inp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n", encoding="utf-8")
    items = mod.extract_translation_items([inp])
    assert len(items) == 1
    assert items[0]["tool_call_id"] == "toolu_123"
    assert items[0]["tool_names"] == ["Read"]
    assert items[0]["max_translated_chars"] >= len(items[0]["source_thinking"])


def test_validate_translation_enforces_translate_only_never_expand():
    mod = load_mod()
    src = "ต้องอ่านไฟล์ a.py ก่อนเพื่อดูว่า error เกิดตรงไหน"
    ok, reason = mod.validate_translation(src, "Read a.py first to locate the error.")
    assert ok is True and reason == "ok"

    # Rejects expansion (bloat)
    bloated = "First, I should carefully open and read a.py so that I can thoroughly inspect every single line of the module and understand all possible root causes of the error in detail."
    ok_b, reason_b = mod.validate_translation(src, bloated)
    assert ok_b is False and reason_b == "expanded"

    # Rejects leftover Thai
    ok_th, reason_th = mod.validate_translation(src, "Read a.py ก่อน to locate the error.")
    assert ok_th is False and reason_th == "contains_thai"

    # Rejects CJK leakage
    ok_cjk, reason_cjk = mod.validate_translation(src, "Read a.py 先 locate error.")
    assert ok_cjk is False and reason_cjk == "contains_cjk"


def test_apply_translations_produces_high_effort_examples_keyed_by_tool_call_id():
    mod = load_mod()
    pool_example = {
        "messages": [
            {"role": "user", "content": "fix a.py"},
            {
                "role": "assistant",
                "content": "",
                "reasoning_content": "",
                "train": False,
                "tool_calls": [{"id": "toolu_123", "type": "function", "function": {"name": "Read", "arguments": {"file_path": "a.py"}}}],
            },
            {"role": "tool", "tool_call_id": "toolu_123", "content": "def f(): pass"},
            {"role": "assistant", "content": "done", "reasoning_content": "", "train": True},
        ],
        "tools": [],
        "reasoning_effort": "off",
        "metadata": {"source": "claude", "model": "claude-opus-5-6", "session": "s1", "slice": "tool", "tokens": 20, "weight": 1.5},
    }
    translations = {"toolu_123": "Read a.py first to locate the error."}
    rewritten, stats = mod.apply_translations([pool_example], translations)
    assert len(rewritten) == 1
    assert stats["examples_rewritten"] == 1
    assert stats["turns_filled"] == 1
    ex = rewritten[0]
    assert ex["reasoning_effort"] == "high"
    assert ex["messages"][1]["reasoning_content"] == "Read a.py first to locate the error."
    assert ex["messages"][1]["train"] is True
    # Assistant turn without thinking becomes train=False under effort=high
    assert ex["messages"][3]["train"] is False
