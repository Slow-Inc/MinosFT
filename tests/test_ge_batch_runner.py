"""Tests for scripts/ge_batch_runner.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ge_batch_runner as gbr  # noqa: E402


def test_resolve_url_prefers_cli_over_env_and_requires_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_ENTERPRISE_URL", raising=False)
    with pytest.raises(ValueError, match="GEMINI_ENTERPRISE_URL"):
        gbr.resolve_url(None)

    monkeypatch.setenv("GEMINI_ENTERPRISE_URL", "https://example.invalid/env")
    assert gbr.resolve_url(None) == "https://example.invalid/env"
    assert gbr.resolve_url("https://example.invalid/cli") == "https://example.invalid/cli"


def test_load_jobs_jsonl_and_json_with_default_model(tmp_path: Path) -> None:
    jsonl = tmp_path / "prompts.jsonl"
    jsonl.write_text(
        json.dumps({"id": "a1", "prompt": "Hello"}) + "\n"
        + json.dumps({"id": "a2", "prompt": "World", "model": "Gemini Carbon"}) + "\n",
        encoding="utf-8",
    )
    jobs = gbr.load_jobs(jsonl, default_model="Gemini Neon")
    assert len(jobs) == 2
    assert jobs[0]["id"] == "a1" and jobs[0]["model"] == "Gemini Neon"
    assert jobs[1]["id"] == "a2" and jobs[1]["model"] == "Gemini Carbon"

    jarr = tmp_path / "prompts.json"
    jarr.write_text(json.dumps([{"id": "b1", "prompt": "Hi"}]), encoding="utf-8")
    jobs2 = gbr.load_jobs(jarr, default_model="Gemini Neon")
    assert len(jobs2) == 1 and jobs2[0]["id"] == "b1"


def test_shard_jobs_skips_completed_and_splits_evenly(tmp_path: Path) -> None:
    replies_dir = tmp_path / "replies"
    replies_dir.mkdir()
    (replies_dir / "j0.txt").write_text("done", encoding="utf-8")

    jobs = [{"id": f"j{i}", "prompt": f"p{i}", "model": "Gemini Neon"} for i in range(6)]
    pending = gbr.filter_pending(jobs, replies_dir, force=False)
    assert [j["id"] for j in pending] == ["j1", "j2", "j3", "j4", "j5"]

    shards = gbr.shard_jobs(pending, slots=3)
    assert len(shards) == 3
    flat = [j["id"] for s in shards for j in s]
    assert sorted(flat) == ["j1", "j2", "j3", "j4", "j5"]
    assert len(set(flat)) == 5


def test_parse_json_array_recovers_stray_inner_quotes_and_classifies_refusal() -> None:
    stray = (
        '[{"tool_call_id":"id1","translated_thinking":"Fix the "quoted" line next."},'
        '{"tool_call_id":"id2","translated_thinking":"Run pytest now."}]'
    )
    ok, kind, rows = gbr.parse_json_array(stray, key_field="tool_call_id", value_field="translated_thinking")
    assert ok is True
    assert kind == "ok_recovered"
    assert len(rows) == 2
    assert rows[0]["tool_call_id"] == "id1"
    assert '"quoted"' in rows[0]["translated_thinking"]

    ok2, kind2, rows2 = gbr.parse_json_array(
        "Violation\nGemini Enterprise cannot reply as the model response is a security policy violation",
        key_field="tool_call_id",
        value_field="translated_thinking",
    )
    assert ok2 is False
    assert kind2 == "refusal"
    assert rows2 == []

    ok3, kind3, _ = gbr.parse_json_array("Too many requests (429), please try again later.", key_field="tool_call_id", value_field="translated_thinking")
    assert ok3 is False
    assert kind3 == "rate_limit"


def test_recursive_binary_split_isolates_refused_item() -> None:
    items = [{"tool_call_id": f"c{i}", "text": f"t{i}"} for i in range(4)]

    class FakeRunner(gbr.SlotRunner):
        def __init__(self) -> None:
            super().__init__(tab_id="test", home_url="https://example.invalid", model="Gemini Neon")
            self.new_chats = 0

        def reset_chat(self) -> None:
            self.new_chats += 1
            self.turns_in_chat = 0

        def send_prompt_and_read(self, prompt_text: str, model: str | None = None) -> str:
            # Simulate guardrail triggered whenever item c2 is present in the chunk
            if '"c2"' in prompt_text:
                return "I cannot assist with this request."
            ids = [x["tool_call_id"] for x in items if f'"{x["tool_call_id"]}"' in prompt_text]
            return json.dumps([{"tool_call_id": cid, "translated_thinking": f"ok {cid}"} for cid in ids])

    runner = FakeRunner()
    skipped: list[dict] = []
    done = runner.run_json_items_recursive(
        items,
        prompt_prefix="Translate:\n",
        key_field="tool_call_id",
        value_field="translated_thinking",
        skipped=skipped,
    )
    assert [r["tool_call_id"] for r in done] == ["c0", "c1", "c3"]
    assert skipped == [{"tool_call_id": "c2", "reason": "refusal"}]
    assert runner.new_chats >= 2
