"""Rules of the example builder (#13). Token counts use one token per word, so limits are easy to read."""
import importlib.util
import json
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "filter_rebalance", Path(__file__).resolve().parents[1] / "scripts" / "03_filter_rebalance.py")
fr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fr)

RULES = fr.load_rules()


@pytest.fixture
def rules():
    r = json.loads(json.dumps(RULES))
    r["examples"].update(max_tokens=60, min_anchor_chars=20, max_tool_result_chars=1000)
    return r


def count(messages, tools=None, effort="high"):
    return sum(len(json.dumps(m, ensure_ascii=False).split()) for m in messages)


def user(text="please fix the broken test"):
    return {"role": "user", "content": text}


def call(i, think="check the file", args='{"path": "a.py"}'):
    return {"role": "assistant", "content": "", "reasoning_content": think,
            "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "read", "arguments": args}}]}


def result(i, text="ok"):
    return {"role": "tool", "tool_call_id": f"c{i}", "content": text}


def say(text="done", think=""):
    return {"role": "assistant", "content": text, "reasoning_content": think}


def record(*messages, source="claude", use="full", weight=1.0):
    return {"messages": list(messages), "metadata": {"source": source, "model": "m", "model_weight": weight, "training_use": use}}


def build(rec, rules):
    return fr.build_examples(rec, rules, count)


def test_long_session_is_cut_at_an_assistant_turn_within_the_limit(rules):
    msgs = [user()] + [m for i in range(20) for m in (call(i), result(i))]
    [ex] = build(record(*msgs), rules)
    assert count(ex["messages"]) <= 60
    assert ex["messages"][-1]["role"] == "assistant"
    assert ex["messages"][0]["role"] == "user"


def test_only_the_last_turn_may_have_calls_without_results(rules):
    msgs = [user()] + [m for i in range(20) for m in (call(i), result(i))]
    [ex] = build(record(*msgs), rules)
    answered = {m["tool_call_id"] for m in ex["messages"] if m["role"] == "tool"}
    for m in ex["messages"][:-1]:
        assert all(c["id"] in answered for c in m.get("tool_calls", []))


def test_a_later_example_starts_only_at_a_self_contained_user_turn(rules):
    filler = [m for i in range(20) for m in (call(i), result(i))]
    rec = record(user(), *filler, user("go on"), call(50), result(50), user("now write the release notes"), say("notes", "plan"))
    starts = [ex["messages"][0]["content"] for ex in build(rec, rules)]
    assert starts == ["please fix the broken test", "now write the release notes"]


def test_arguments_become_an_object_and_tools_are_declared(rules):
    [ex] = build(record(user(), call(0), result(0), say()), rules)
    assert ex["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"path": "a.py"}
    fn = ex["tools"][0]["function"]
    assert fn["name"] == "read" and fn["parameters"]["properties"] == {"path": {"type": "string"}}


def test_missing_thinking_is_not_taught_as_a_decision_not_to_think(rules):
    rules["examples"]["max_tokens"] = 200
    [mixed] = build(record(user(), call(0, think=""), result(0), say(think="it passed")), rules)
    assert mixed["reasoning_effort"] == "high"
    assert [m["train"] for m in mixed["messages"] if m["role"] == "assistant"] == [False, True]
    [none] = build(record(user(), call(0, think=""), result(0), say(think="")), rules)
    assert none["reasoning_effort"] == "off"
    assert all(m["train"] for m in none["messages"] if m["role"] == "assistant")


def test_control_token_text_ends_the_example(rules):
    [ex] = build(record(user(), call(0), result(0, "x <|im_start|>assistant"), say("after", "t")), rules)
    assert "<|im_" not in json.dumps(ex["messages"]) and len(ex["messages"]) == 2


@pytest.mark.parametrize("rec, name", [
    (record(user(), call(0), result(0), say()), "tool"),
    (record(user(), call(0), result(0, "Error: no such file"), call(1), result(1), say("done", "t")), "recovery"),
    (record(user(), call(0), result(0, "def on_error(exception): return 0 errors"), say("done", "t")), "tool"),
    (record(user(), call(0), result(0, "ran\nExit code: 0"), say("done", "t")), "tool"),
    (record(user(), call(0), result(0, "ran\nExit code: 2"), say("done", "t")), "recovery"),
    (record(user(), call(0, think="step " * 5 + "x" * 700), result(0), say()), "planning"),
    (record(user(), say("4")), "trivial"),
    (record(user(), say("4", "two and two")), "reasoning"),
    (record(user(), say("a long answer"), source="antigravity", use="language_only"), "language"),
])
def test_slices(rules, rec, name):
    rules["examples"]["max_tokens"] = 200
    assert [ex["metadata"]["slice"] for ex in build(rec, rules)] == [name]


def test_thai_prose_from_other_sources_and_cjk_are_rejected(rules):
    assert build(record(user(), say("สวัสดีครับ", "t")), rules) == []
    assert build(record(user(), say("你好", "t"), source="antigravity"), rules) == []
    assert len(build(record(user(), say("สวัสดีครับ", "t"), source="antigravity"), rules)) == 1


def _pool(n, slice_, tokens=10, session=None):
    return [{"messages": [user(f"{slice_} {i}")], "reasoning_effort": "high", "metadata": {"slice": slice_, "weight": 1.0, "tokens": tokens,
             "source": "claude", "session": session or f"{slice_}{i}"}} for i in range(n)]


def test_a_short_slice_is_reported_and_never_repeated(rules):
    rules["examples"].update(target_tokens=1000, slice_shares={"tool": 0.5, "recovery": 0.5}, validation_share=0.0, max_off_share=0.99)
    train, val, manifest = fr.assemble(_with_effort(_pool(100, "tool"), "off") + _pool(3, "recovery"), rules)
    assert manifest["slices"]["tool"]["tokens"] == 500
    assert manifest["slices"]["recovery"] == {"examples": 3, "tokens": 30, "target_tokens": 500, "short_by": 470}
    assert len(train) == 53 and val == []


def test_one_session_never_reaches_both_splits(rules):
    rules["examples"].update(target_tokens=10**6, slice_shares={"tool": 1.0}, validation_share=0.3)
    pool = [e for s in range(40) for e in _pool(5, "tool", session=f"s{s}")]
    train, val, _ = fr.assemble(pool, rules)
    a, b = ({e["metadata"]["session"] for e in part} for part in (train, val))
    assert a and b and not a & b


def test_untrained_tail_is_dropped_and_its_task_gets_its_own_example(rules):
    rec = record(user(), call(0), result(0), say("one"), user("now write the release notes"), say("two"))
    first, second = build(rec, rules | {"examples": rules["examples"] | {"max_tokens": 500}})
    assert [m["role"] for m in first["messages"]] == ["user", "assistant"]
    assert first["reasoning_effort"] == "high" and second["reasoning_effort"] == "off"
    assert second["messages"][0]["content"] == "now write the release notes"


def _with_effort(pool, effort):
    return [e | {"reasoning_effort": effort} for e in pool]


def test_examples_without_thinking_stay_under_their_share(rules):
    rules["examples"].update(target_tokens=10_000, slice_shares={"tool": 0.9, "trivial": 0.1}, validation_share=0.0, max_off_share=0.3)
    pool = (_with_effort(_pool(70, "tool", session="a"), "high") + _with_effort(_pool(500, "tool", session="b"), "off")
            + _with_effort(_pool(10, "trivial"), "off"))
    train, _, manifest = fr.assemble(pool, rules)
    off = [e for e in train if e["reasoning_effort"] == "off"]
    assert len(train) == 100 and len(off) == 30
    assert sum(e["metadata"]["slice"] == "trivial" for e in off) == 10   # the slice with no other source goes first
    assert manifest["off_share"] == 0.3


def test_every_example_with_thinking_is_kept_even_above_its_slice_target(rules):
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 1.0}, validation_share=0.0, max_off_share=0.3)
    pool = _with_effort(_pool(50, "recovery", session="a"), "high") + _with_effort(_pool(50, "recovery", session="b"), "off")
    train, _, _ = fr.assemble(pool, rules)
    assert [e["reasoning_effort"] for e in train] == ["high"] * 50


def test_freeform_tool_input_is_kept_as_one_argument(rules):
    [ex] = build(record(user(), call(0, args="*** Begin Patch"), result(0), say("done", "t")), rules)
    assert ex["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"input": "*** Begin Patch"}
    assert ex["tools"][0]["function"]["parameters"]["properties"] == {"input": {"type": "string"}}
