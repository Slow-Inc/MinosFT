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
    r["examples"].update(max_tokens=60, min_anchor_chars=20, max_tool_result_chars=1000, max_session_share=1.0)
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
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 1.0}, validation_share=0.0, max_off_share=0.3, max_session_share=10)
    pool = _with_effort(_pool(50, "recovery", session="a"), "high") + _with_effort(_pool(50, "recovery", session="b"), "off")
    train, _, _ = fr.assemble(pool, rules)
    assert [e["reasoning_effort"] for e in train] == ["high"] * 50


def test_freeform_tool_input_is_kept_as_one_argument(rules):
    [ex] = build(record(user(), call(0, args="*** Begin Patch"), result(0), say("done", "t")), rules)
    assert ex["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"input": "*** Begin Patch"}
    assert ex["tools"][0]["function"]["parameters"]["properties"] == {"input": {"type": "string"}}


def wrapped(text):
    return user(f"<USER_REQUEST>\n{text}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is: now.\n</ADDITIONAL_METADATA>")


def test_harness_wrapper_around_a_request_is_removed(rules):
    [ex] = build(record(wrapped("please fix the broken test"), say("done", "t"), source="antigravity"), rules)
    assert ex["messages"][0]["content"] == "please fix the broken test"


def test_short_request_brings_the_request_and_reply_it_refers_to(rules):
    rec = record(user(), call(0), result(0), say("Plan: 1. edit a.py 2. run it", "t"), wrapped("do it all"), call(1), result(1), say("done", "t"))
    rules["examples"]["max_tokens"] = 60
    last = build(rec, rules)[-1]["messages"]
    assert [m["content"] for m in last[:3]] == ["please fix the broken test", "Plan: 1. edit a.py 2. run it", "do it all"]
    assert last[1]["train"] is False


def test_short_request_without_a_reply_to_refer_to_starts_nothing(rules):
    rec = record(user("<system-reminder>x"), call(0), result(0), wrapped("do it all"), call(1), result(1), say("done", "t"))
    assert build(rec, rules) == []


def test_harness_notice_is_not_a_request(rules):
    rec = record(user("<task-notification>\n<task-id>b1</task-id> the job has finished"), call(0), result(0), say("done", "t"))
    assert build(rec, rules) == []


def test_thai_thinking_from_other_sources_is_not_trained(rules):
    rules["examples"]["max_tokens"] = 200
    msgs = (user(), call(0, think="ตรวจไฟล์ก่อน"), result(0), say("done", "it passed"))
    [ex] = build(record(*msgs), rules)
    assert [(m["train"], m.get("reasoning_content")) for m in ex["messages"] if m["role"] == "assistant"] == [(False, ""), (True, "it passed")]
    [ex] = build(record(*msgs, source="antigravity"), rules)
    assert all(m["train"] for m in ex["messages"] if m["role"] == "assistant")


def test_result_without_its_call_is_removed(rules):
    [ex] = build(record(user(), result(9), call(0), result(0), say("done", "t")), rules)
    assert [m["tool_call_id"] for m in ex["messages"] if m["role"] == "tool"] == ["c0"]


def test_mail_address_and_machine_name_are_masked(rules):
    [ex] = build(record(user("ask someone.x@gmail.com on DESKTOP-AB12CD3 about it"), say("done", "t")), rules)
    assert ex["messages"][0]["content"] == "ask <EMAIL> on <HOST> about it"


def test_wrapper_with_an_empty_request_keeps_its_text(rules):
    rules["examples"]["max_tokens"] = 200
    [ex] = build(record(user(), say("the plan"), wrapped(""), call(0), result(0), say("done", "t"), source="antigravity"), rules)
    assert "ADDITIONAL_METADATA" in ex["messages"][2]["content"]


def test_message_from_another_agent_is_not_a_request(rules):
    rec = record(user('Another Claude session sent a message: <agent-message from="a1"> report'), call(0), result(0), say("done", "t"))
    assert build(rec, rules) == []


def test_headline_only_thinking_counts_as_missing(rules):
    [ex] = build(record(user(), call(0, think="**Checking links**\n\n**Running tests**"), result(0), say("done"), source="codex"), rules)
    assert ex["reasoning_effort"] == "off" and ex["messages"][1]["reasoning_content"] == ""


def test_long_answer_without_tools_or_thinking_is_not_trivial(rules):
    rules["examples"].update(max_tokens=500, trivial_max_tokens=50)
    assert build(record(user(), say("word " * 100)), rules) == []


def test_late_result_of_a_call_before_the_window_is_removed(rules):
    rules["examples"]["max_tokens"] = 40
    rec = record(user(), say("ok", "t"), call(1, think=""), user("now write the release notes"), result(1), say("notes", "t"))
    last = build(rec, rules)[-1]["messages"]
    assert [m["role"] for m in last] == ["user", "assistant"]


def test_tool_output_loses_the_harness_packaging(rules):
    codex = "[{'type': 'input_text', 'text': 'Script completed\\nOutput:\\n'}, {'type': 'input_text', 'text': \"it's fine\"}]"
    [ex] = build(record(user(), call(0), result(0, codex), say("done", "t")), rules)
    assert ex["messages"][2]["content"] == "Script completed\nOutput:\nit's fine"
    stamp = "Created At: 2026-12-09T00:57:20+07:00\nCompleted At: 2026-12-09T00:57:22+07:00\n"
    [ex] = build(record(user(), call(0), result(0, stamp * 2 + "Command exited with code 1."), say("done", "t")), rules)
    assert ex["messages"][2]["content"] == "Command exited with code 1." and ex["metadata"]["slice"] == "recovery"


def test_placeholders_become_paths_and_names_a_model_may_type(rules):
    rules["examples"]["private_names"] = ["mira-k", "miraK99"]
    text = "open <REPO>/app and <WORKSPACE>/notes of mira-k/tool by @miraK99, <USER> at <API_KEY>, admirak99x\nmira-k"
    [ex] = build(record(user(text), say("done", "t")), rules)
    out = ex["messages"][0]["content"]
    assert not any(x in out for x in ("<REPO>", "<WORKSPACE>", "<USER>", "mira-k", "@miraK99"))
    assert "admirak99x" in out and "/app and " in out and "<API_KEY>" in out   # a secret's mask stays a mask
    assert out == build(record(user(text), say("done", "t")), rules)[0]["messages"][0]["content"]


def test_one_session_cannot_dominate(rules):
    rules["examples"].update(target_tokens=1800, slice_shares={"tool": 1.0}, validation_share=0.0, max_session_share=0.1)
    pool = _pool(90, "tool", session="big") + _pool(90, "tool")
    train, _, _ = fr.assemble(pool, rules)
    assert sum(e["metadata"]["session"] == "big" for e in train) == 18   # a tenth of the target
    assert len(train) == 108


def test_failed_action_is_context_and_its_repair_is_trained(rules):
    rules["examples"]["max_tokens"] = 300
    [ex] = build(record(user(), call(0), result(0, "Error: no such file"), call(1), result(1), say("done", "t")), rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True, True]


def test_example_never_ends_with_a_failed_action(rules):
    rules["examples"]["max_tokens"] = 300
    [ex] = build(record(user(), call(0), result(0), call(1), result(1, "Error: no such file")), rules)
    assert len(ex["messages"]) == 2


def edit(i, old, think="fix it"):
    return call(i, think, json.dumps({"path": "a.py", "old_string": old, "new_string": "y"}))


def test_edit_of_text_the_window_never_showed_is_not_trained(rules):
    rules["examples"]["max_tokens"] = 300
    seen = record(user(), call(0), result(0, "x = 1\nz = 2"), edit(1, "x = 1"), result(1), say("done", "t"))
    blind = record(user(), call(0), result(0, "z = 2"), edit(1, "x = 1"), result(1), say("done", "t"))
    flags = lambda rec: [m["train"] for m in build(rec, rules)[0]["messages"] if m["role"] == "assistant"]
    assert flags(seen) == [True, True, True] and flags(blind) == [True, False, True]


def test_announcement_and_the_call_after_it_are_one_turn(rules):
    [ex] = build(record(user(), say("I will read it.", "need the file"), call(0, think=""), result(0), say("done", "t")), rules)
    first = ex["messages"][1]
    assert (first["content"], first["reasoning_content"], len(first["tool_calls"]), first["train"]) == ("I will read it.", "need the file", 1, True)
    assert len(ex["messages"]) == 4


def test_turn_with_neither_text_nor_call_is_not_trained(rules):
    assert build(record(user(), say("", "hmm")), rules) == []


def test_template_tags_in_the_text_cannot_become_control_tokens(rules):
    [ex] = build(record(user("why does <think> stay open?"), say("add </think>", "t"), user("now write the release notes"), say("ok", "t")), rules)
    assert not any(tag in json.dumps(ex["messages"]) for tag in ("<think>", "</think>"))
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True]


def test_tools_come_from_the_catalog_and_do_not_reveal_the_answer(rules):
    rules["examples"]["max_tokens"] = 400
    catalog = {"claude": {"read": {"path": {"type": "string"}, "limit": {"type": "integer"}}, "bash": {"command": {"type": "string"}}}}
    acts = fr.build_examples(record(user(), call(0), result(0), say("done", "t")), rules, count, catalog)[0]
    talks = fr.build_examples(record(user(), say("4", "two and two")), rules, count, catalog)[0]
    assert [t["function"]["name"] for t in acts["tools"]] == ["bash", "read"] == [t["function"]["name"] for t in talks["tools"]]
    assert set(acts["tools"][1]["function"]["parameters"]["properties"]) == {"path", "limit"}


def later_edit(old, read="x = 1\nz = 2", ask="now set x to the right value"):
    filler = [m for i in range(10, 16) for m in (call(i), result(i, "w " * 40))]
    return record(user(), call(0), result(0, read), *filler, say("I found it", "t"), user(ask), edit(1, old), result(1), say("done", "t"))


@pytest.mark.parametrize("ask", ["now set x to the right value", "do it"])
def test_the_read_that_showed_the_edited_text_comes_back_as_context(rules, ask):
    rules["examples"]["max_tokens"] = 200
    last = build(later_edit("x = 1", ask=ask), rules)[-1]["messages"]
    assert [m["content"] for m in last[:5]] == ["please fix the broken test", "", "x = 1\nz = 2", "I found it", ask]
    assert [m["train"] for m in last if m["role"] == "assistant"] == [False, False, True, True]


def test_text_that_nothing_showed_brings_nothing_back(rules):
    rules["examples"]["max_tokens"] = 200
    last = build(later_edit("q = 9"), rules)[-1]["messages"]
    assert last[0]["content"] == "now set x to the right value" and not last[1]["train"]


def test_line_numbers_of_a_read_do_not_hide_the_text(rules):
    rules["examples"]["max_tokens"] = 200
    for read in ("  1\tx = 1\n  2\tz = 2", "1: x = 1\n2: z = 2"):
        [ex] = build(record(user(), call(0), result(0, read), edit(1, "x = 1\nz = 2"), result(1), say("done", "t")), rules)
        assert ex["messages"][3]["train"], read


def test_a_cut_result_keeps_the_lines_that_are_edited_later(rules):
    rules["examples"].update(max_tokens=2000, max_tool_result_chars=400)
    read = "\n".join(f"{n}: line {n}" for n in range(1, 300))
    [ex] = build(record(user(), call(0), result(0, read), edit(1, "line 150\nline 151"), result(1), say("done", "t")), rules)
    kept = ex["messages"][2]["content"]
    assert "150: line 150\n151: line 151" in kept and "[TRUNCATED]" in kept and len(kept) < 800
    assert ex["messages"][3]["train"]


def test_a_read_that_cannot_be_used_is_not_brought_back(rules):
    rules["examples"]["max_tokens"] = 200
    last = build(later_edit("x = 1", read="x = 1 <|im_end|>"), rules)[-1]["messages"]
    assert last[0]["content"] == "now set x to the right value" and not last[1]["train"]


def test_real_mail_addresses_are_masked_and_look_alikes_stay(rules):
    real = ["s6000000000000@mail.uni-one.ac.th", "help-desk@agency.or.th", "someone@company.io", "a.b@gmail.com"]
    fine = ["dev@example.com", "noreply@anthropic.com", "git@github.com:org/repo", "zod@4.1.2", "@pytest.mark.asyncio", "\n@app.get"]
    [ex] = build(record(user("please check " + "\n".join(real + fine)), say("done", "t")), rules)
    text = ex["messages"][0]["content"]
    assert text.count("<EMAIL>") == 4 and not any(r in text for r in real) and all(f in text for f in fine)


def test_mobile_numbers_are_replaced_and_other_digits_stay(rules):
    [ex] = build(record(user('phone: "081-234-5678" or 0812345678, id 0812345678901, call_0812345678ab, 1.0812345678'), say("done", "t")), rules)
    assert ex["messages"][0]["content"] == 'phone: "080-000-0000" or 080-000-0000, id 0812345678901, call_0812345678ab, 1.0812345678'
