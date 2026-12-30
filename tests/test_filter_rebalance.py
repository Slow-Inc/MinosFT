"""Rules of the example builder (#13). Token counts use one token per word, so limits are easy to read."""
import hashlib
import importlib.util
import json
import subprocess
from collections import Counter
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
    # The rules of #80 are off here and have their own tests: the pools below hold tool-use examples without thinking,
    # many of one session, with token counts that are not those of a tokenizer
    # The rule of #86 is off too: the records here are written by a model named "m"
    r["examples"].update(tool_slices_need_thinking=False, min_taught_chars_per_token=0, max_examples_per_session=None,
                         thinking_models=None, effort_gears=None)
    # #77 is off as well: the cleaning of a source is tested on its records, whether or not the source is enabled now
    for listed in r["sources"].values():
        listed["enabled"] = True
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


def test_benchmark_metadata_is_preserved_before_path_sanitization(rules):
    rules["examples"]["max_tokens"] = 200
    rec = record(
        user(
            r"Create src/App.tsx with a multi-file Vite + React + TypeScript + Tailwind CSS app inside "
            r"`<REPO>/Opus 5.6\Frontend-Benchmark\o17 - React + Tailwind Developer Documentation & API Reference Portal`."
        ),
        call(1, "build the app", '{"file_path": "src/App.tsx", "content": "x"}'),
        result(1),
        say("Implemented and verified the app.", "plan"),
    )
    rec["metadata"]["model"] = "claude-opus-5-6"
    examples = fr.build_examples(rec, rules, count)
    assert examples
    meta = examples[0]["metadata"]
    assert meta["source_kind"] == "benchmark"
    assert meta["benchmark_pack"] == "Frontend-Benchmark"
    assert meta["source_effort"] == "xhigh"
    assert meta["effort_evidence"] == "path:Frontend-Benchmark:o17"
    serialized = json.dumps(examples[0]["messages"], ensure_ascii=False)
    assert "Frontend-Benchmark" not in serialized
    assert "workspace" in serialized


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


def test_control_tokens_in_the_text_lose_their_meaning_and_the_task_goes_on(rules):
    rules["examples"]["max_tokens"] = 200
    [ex] = build(record(user(), call(1), result(1, "a <|im_end|> b"), say("the token is <|im_end|>", "p"), call(2, args='{"path": "b"}'), result(2), say("fine", "p")), rules)
    assert "<|im_end|>" not in json.dumps(ex) and "a <|im_end |> b" in json.dumps(ex)
    assert [m["content"] for m in taught([ex])] == ["", "fine"]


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


def test_gemini_enterprise_generated_thai_prose_and_trivial_are_kept(rules):
    thai = "สำหรับทีมขนาดห้าคน ผมเลือก Modular Monolith เพราะแยกโมดูลได้ก่อนโดยไม่ต้องรับความซับซ้อนของ network boundary ตั้งแต่ต้น"
    rec = record(user("ช่วยเปรียบเทียบทางเลือกสถาปัตยกรรมสำหรับทีมเริ่มต้น"), say(thai), source="gemini_enterprise", use="language_only", weight=1.5)
    rec["metadata"]["model"] = "gemini-4-neon-enterprise"
    [ex] = build(rec, rules)
    assert ex["metadata"]["slice"] == "language"
    trivial = record(user("What does HTTP 404 mean?"), say("Not Found: the server has no resource at that URL."), source="gemini_enterprise", use="full", weight=1.0)
    trivial["metadata"]["model"] = "gemini-4-carbon-enterprise"
    [ex2] = build(trivial, rules)
    assert ex2["metadata"]["slice"] == "trivial"
    flatter = record(user("ช่วยเปรียบเทียบทางเลือกสถาปัตยกรรมสำหรับทีมเริ่มต้น"), say("คำถามนี้ถูกต้องที่สุดครับ " + thai), source="gemini_enterprise", use="language_only", weight=1.5)
    assert build(flatter, rules) == []


def _pool(n, slice_, tokens=10, session=None):
    prefix = f"{session} " if session else ""
    return [{"messages": [user(f"{prefix}{slice_} {i}")], "reasoning_effort": "high", "metadata": {"slice": slice_, "weight": 1.0, "tokens": tokens,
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
    """The rule of a slice that `high_pass_share` does not name."""
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 1.0}, validation_share=0.0, max_off_share=0.3, max_session_share=10,
                             high_pass_share={})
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


@pytest.mark.parametrize("model, kept", [("claude-fable-5-2", True), ("claude-opus-5-6", True), ("claude-opus-5-5", False)])
def test_thinking_with_thai_text_is_kept_for_the_models_that_may_write_thai(rules, model, kept):
    """One quoted Thai word used to erase the whole thinking, and the turn was then taught as if nothing had been thought (#72)."""
    rec = record(user(), call(0, think="The heading says ร้านไม้, so I check a.py"), result(0), say("done", "it passed"))
    rec["metadata"]["model"] = model
    rules["examples"]["max_tokens"] = 200
    [ex] = build(rec, rules)
    first = ex["messages"][1]
    assert (first["train"], "ร้านไม้" in first["reasoning_content"]) == (kept, kept)


def test_opening_an_unseen_picture_is_not_a_guessed_path(rules):
    """A script builds the names of its screenshots, so the full name never appears before the picture is opened (#72)."""
    rules["examples"]["max_tokens"] = 300
    msgs = [user(), named(1, "Bash", command="node shot.mjs --all"), result(1, "3 shots"), named(2, "Read", file_path="out/hero-390.png"), result(2, ""),
            say("It looks fine.", "seen"), named(3, "Read", file_path="src/never_named.py"), result(3), say("done", "ok")]
    paths = [c["function"]["arguments"].get("file_path") for m in taught(build(record(*msgs), rules)) for c in m.get("tool_calls") or []]
    assert "out/hero-390.png" in paths and "src/never_named.py" not in paths


@pytest.mark.parametrize("text, masked", [("desktop-contact", False), ("desktop-gallery.png", False),
                                          ("DESKTOP-AB12CD3", True), ("remote_desktop-ab12cd3", True), ("DESKTOP-ABCDEFG", True)])
def test_only_a_host_name_is_masked_as_one(rules, text, masked):
    [ex] = build(record(user(f"please look at {text} for me"), say("done", "t")), rules)
    assert ("<HOST>" in ex["messages"][0]["content"]) == masked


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


def test_progress_lines_of_a_thinking_summary_are_removed_and_the_thoughts_kept(rules):
    """Claude Code's thinking summaries put such lines between the thoughts of a long write; they are not reasoning (#93)."""
    think = ("The parser drops the last row, so read it first.\n\nStill writing the code...\n\nWriting the test file\u2026\n\n"
             "Still working on the layout section...\n\nStill writing index.html...\n\nThen run the suite.")
    [ex] = build(record(user(), call(0, think=think), result(0), say("done")), rules)
    assert ex["messages"][1]["reasoning_content"] == "The parser drops the last row, so read it first.\n\nThen run the suite."


def test_a_thought_that_starts_like_a_progress_line_is_kept(rules):
    rules["examples"]["max_tokens"] = 70
    think = ("Still failing after the fix, so the cause is elsewhere.\n\nStill need to check the parser...\n\n"
             "Writing to a.py first. Then the test...\n\nStill writing the code. Almost done...\n\nStill writing this by hand is slow; use the helper.")
    [ex] = build(record(user(), call(0, think=think), result(0), say("done")), rules)
    assert ex["messages"][1]["reasoning_content"] == think


@pytest.mark.parametrize("think", ["Still writing the code...\n\nStill writing the styles...",
                                   "**Building the page**\n\nStill writing the code..."])
def test_thinking_of_progress_lines_only_counts_as_missing(rules, think):
    """Also under a headline, which by itself counts as missing."""
    [ex] = build(record(user(), call(0, think=think), result(0), say("done")), rules)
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


@pytest.mark.parametrize("output", [
    "FAILED tests/test_a.py::test_add - assert 1 == 2\n1 failed in 0.1s",
    "src/a.ts(3,5): error TS2345: wrong type\nExit code: 2",
    "FAILED tests/test_a.py::test_load - FileNotFoundError: [Errno 2] No such file or directory: 'cfg.yaml'",
    "E   AssertionError: boom\nExit code: 1",
    "==== 2 failed, 3 passed in 0.1s ====\nExit code: 1",
    "ERROR collecting tests/test_a.py\nExit code: 2",
    "FAILED (failures=1)",
    "ERROR: test_add (tests.test_a.T)\nExit code: 1",
    "--- FAIL: TestAdd (0.00s)\nExit code: 1",
    "FAIL\tpkg/a\t0.01s\nExit code: 1",
    "test result: FAILED. 0 passed; 1 failed\nExit code: 101",
    "error[E0308]: mismatched types\nExit code: 101",
    "error: could not compile `a`\nExit code: 101",
    "Tests:       1 failed, 2 passed, 3 total\nExit code: 1",
    " Tests  1 failed | 3 passed (4)\nExit code: 1",
    "(fail) add > works\nExit code: 1",
    "\u2716 1 problem (1 error, 0 warnings)\nExit code: 1",
    "Found 3 errors.\nExit code: 1",
    "Program.cs(3,5): error CS1002: ; expected\nExit code: 1",
    "Build FAILED.\nExit code: 1",
    "50% tests passed, 1 tests failed out of 2\nExit code: 8",
    "a.c:3:5: error: expected ';' before 'return'\nExit code: 2",
])
def test_a_test_or_build_run_that_finds_a_failure_is_taught(rules, output):
    """Running the check that shows the bug is the right step; only the result is bad news (#36)."""
    rules["examples"]["max_tokens"] = 400
    msgs = [user(), named(0, "Bash", command="pytest -q"), result(0, output),
            named(1, "Bash", command="sed -i s/x/y/ a.py"), result(1), say("fixed", "t")]
    [ex] = build(record(*msgs), rules)
    assert ex["metadata"]["slice"] == "recovery"
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True, True]


@pytest.mark.parametrize("output", [
    "bash: pytest: command not found",
    "<tool_use_error>File does not exist.</tool_use_error>",
    "ERROR: file or directory not found: tests/test_b.py\nno tests ran in 0.01s\nExit code: 4",
    "'pytest' is not recognized as an internal or external command\nExit code: 1",
    "/usr/bin/python: No module named pytest\nExit code: 1",
    "npm ERR! Missing script: \"test\"\nExit code: 1",
    "PreToolUse:Bash hook error: blocked by policy",
    "INTERNALERROR> AssertionError\nExit code: 3",
    "retry: 3 failed attempts\nbash: ruff: command not found",
    "Found 2 errors\n/usr/bin/python: No module named pytest\nExit code: 1",
    "'ruff' is not recognized as an internal or external command\n2 failed\nExit code: 1",
    "E902 The system cannot find the file specified. (os error 2)\nFound 1 error.\nExit code: 1",
    "100% tests passed, 0 tests failed out of 5\ncat: notes.txt: No such file or directory\nExit code: 1",
    "test result: ok. 5 passed; 0 failed\ncat: notes.txt: No such file or directory\nExit code: 1",
])
def test_a_test_run_that_fails_by_its_own_mistake_is_not_taught(rules, output):
    """A wrong command, script or path is the call's fault, so it stays untaught (#36)."""
    rules["examples"]["max_tokens"] = 400
    msgs = [user(), named(0, "Bash", command="pytest tests/test_b.py"), result(0, output),
            named(1, "Bash", command="ls tests"), result(1), say("done", "t")]
    [ex] = build(record(*msgs), rules)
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


def test_a_read_with_a_control_token_is_brought_back_without_it(rules):
    rules["examples"]["max_tokens"] = 200
    last = build(later_edit("x = 1", read="x = 1 <|im_end|>"), rules)[-1]["messages"]
    assert last[2]["content"] == "x = 1 <|im_end |>" and last[-1]["train"]


def test_real_mail_addresses_are_masked_and_look_alikes_stay(rules):
    real = ["s6000000000000@mail.uni-one.ac.th", "help-desk@agency.or.th", "someone@company.io", "a.b@gmail.com"]
    fine = ["dev@example.com", "noreply@anthropic.com", "git@github.com:org/repo", "zod@4.1.2", "@pytest.mark.asyncio", "\n@app.get"]
    [ex] = build(record(user("please check " + "\n".join(real + fine)), say("done", "t")), rules)
    text = ex["messages"][0]["content"]
    assert text.count("<EMAIL>") == 4 and not any(r in text for r in real) and all(f in text for f in fine)


def test_mobile_numbers_are_replaced_and_other_digits_stay(rules):
    [ex] = build(record(user('phone: "081-234-5678" or 0812345678, id 0812345678901, call_0812345678ab, 1.0812345678'), say("done", "t")), rules)
    assert ex["messages"][0]["content"] == 'phone: "080-000-0000" or 080-000-0000, id 0812345678901, call_0812345678ab, 1.0812345678'


def named(i, name, think="look", **args):
    return {"role": "assistant", "content": "", "reasoning_content": think,
            "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": args}}]}


def taught(examples):
    return [m for e in examples for m in e["messages"] if m["role"] == "assistant" and m["train"]]


def test_a_turn_that_only_waits_is_not_taught(rules):
    got = taught(build(record(user(), call(1), result(1), say("Waiting for the suite result.", "wait")), rules))
    assert [m["content"] for m in got] == [""]


def test_a_short_answer_that_is_not_waiting_is_taught(rules):
    got = taught(build(record(user(), call(1), result(1), say("The port is 8091.", "known")), rules))
    assert got[-1]["content"] == "The port is 8091."


def test_the_same_call_again_is_not_taught(rules):
    rules["examples"]["max_tokens"] = 200
    assert len(taught(build(record(user(), call(1), result(1), call(2), result(2), say("done", "ok")), rules))) == 2


def test_the_tests_run_again_after_a_change_are_taught(rules):
    rules["examples"]["max_tokens"] = 300
    msgs = [user(), named(1, "Bash", command="pytest"), result(1), named(2, "Bash", command="sed -i s/a/b/ a.py"), result(2),
            named(3, "Bash", command="pytest"), result(3), say("done", "ok")]
    assert len(taught(build(record(*msgs), rules))) == 4


def _reads_again_after(first):
    """A turn that makes `first` and then reads the file its last turn read."""
    read = {"name": "Read", "arguments": {"file_path": "C:/x/out/report.txt"}}
    both = {"role": "assistant", "content": "", "reasoning_content": "again", "tool_calls": [
        {"id": "c3", "type": "function", "function": first}, {"id": "c4", "type": "function", "function": read}]}
    return [user("make out/report.txt and check it"), named(1, "Bash", command="python report.py"), result(1),
            {**named(2, "Read"), "tool_calls": [{"id": "c2", "type": "function", "function": read}]}, result(2),
            both, result(3), result(4), say("done", "ok")]


def test_a_file_read_again_after_the_turn_wrote_it_anew_is_taught(rules):
    """To take a screenshot again and look at the same file is not to repeat the last call (#99)."""
    rules["examples"]["max_tokens"] = 400
    written = build(record(*_reads_again_after({"name": "Bash", "arguments": {"command": "python report.py --wide"}})), rules)
    only_read = build(record(*_reads_again_after({"name": "Grep", "arguments": {"pattern": "total", "path": "C:/x/out/report.txt"}})), rules)
    assert [len(taught(written)), len(taught(only_read))] == [4, 3]


def test_opening_a_file_that_nothing_mentioned_is_not_taught(rules):
    rules["examples"]["max_tokens"] = 200
    msgs = [user("please fix the test in app/main.py"), named(1, "Read", file_path="C:/x/app/main.py"), result(1, "import helper # helper.py"),
            named(2, "Read", file_path="C:/x/app/helper.py"), result(2), named(3, "Read", file_path="C:/x/docs/plan.md"), result(3), say("ok", "k")]
    names = [m["tool_calls"][0]["function"]["arguments"]["file_path"] for m in taught(build(record(*msgs), rules)) if m.get("tool_calls")]
    assert names == ["C:/x/app/main.py", "C:/x/app/helper.py"]


def test_a_turn_that_follows_a_picture_is_not_taught(rules):
    rules["examples"]["max_tokens"] = 200
    msgs = [user("please look at the picture shot.png"), named(1, "Read", file_path="C:/x/shot.png"), result(1, ""), say("The button is red.", "I see"),
            user("now please list all the files here"), named(2, "Bash", command="ls"), result(2)]
    assert [m["content"] for m in taught(build(record(*msgs), rules))] == ["", ""]


def test_a_mask_is_never_taught(rules):
    msgs = [user(), named(1, "Bash", command="curl -H 'x: [REDACTED_KEY]' a"), result(1), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*msgs), rules))] == ["done"]


def test_bookkeeping_calls_of_one_harness_disappear(rules):
    rules["examples"]["max_tokens"] = 200
    both = named(1, "update_focus", focus="reading")
    both["tool_calls"].append({"id": "c2", "type": "function", "function": {"name": "read_file", "arguments": {"Path": "a.py"}}})
    [ex] = build(record(user("please fix a.py in this repo"), both, result(1), result(2, "x = 1"), named(3, "update_steps", steps=[]), result(3),
                        say("done", "ok"), source="antigravity"), rules)
    assert [c["function"]["name"] for m in ex["messages"] for c in m.get("tool_calls") or []] == ["read_file"]
    assert "update_focus" not in json.dumps(ex)


def test_claude_artifacts_mcp_glob_calls_disappear(rules):
    rules["examples"]["max_tokens"] = 300
    msgs = [
        user("build a landing page in this repo"),
        named(1, "mcp__claude-artifacts__guide", topic="design"),
        result(1, "# Pages\nAn artifact style guide..."),
        named(2, "Write", file_path="index.html", content="<h1>hi</h1>"),
        result(2, "ok"),
        named(3, "mcp__claude-artifacts__publish_files", files=["index.html"]),
        result(3, "published"),
        say("built index.html", "ok"),
    ]
    [ex] = build(record(*msgs, source="claude"), rules)
    names = [c["function"]["name"] for m in ex["messages"] for c in m.get("tool_calls") or []]
    assert names == ["Write"]
    assert "mcp__claude-artifacts__" not in json.dumps(ex)


@pytest.mark.parametrize("path", [
    "C:/Users/alice/AppData/Local/Temp/claude/0a1b2c3d4e5f6a7b/a0f5d992-b9fa-4dde-9719-1b3252d6eceb/scratchpad/render.py",
    "C:/Users/alice/AppData/Local/Temp/claude/<WORKSPACE_SLUG>/a0f5d992-b9fa-4dde-9719-1b3252d6eceb/scratchpad/render.py",
    "$TEMP/claude/s/460805242791/scratchpad/render.py",
    "$env:TEMP/claude/s/460805242791/scratchpad/render.py",
])
def test_a_scratchpad_of_an_older_harness_or_under_a_variable_is_normalized_too(rules, path):
    """#99: 456 such paths are left in v3.1, 108 of them in taught turns; they name a folder that only Claude Code makes."""
    rules["examples"]["max_tokens"] = 500
    msgs = [user("render the frames and report"), named(1, "Bash", command=f"python {path}"), result(1, "rendered"), say("rendered", "ok")]
    [ex] = build(record(*msgs, source="claude"), rules)
    assert ex["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"command": "python ./tmp_work/render.py"}


def test_claude_scratchpad_paths_are_normalized(rules):
    rules["examples"]["max_tokens"] = 500
    msgs = [
        user(r"render frames in C:/work/Opus 5.6/Underspecified-Benchmark/u01 - demo"),
        named(1, "Bash", command=r"python C:/Users/alice/AppData/Local/Temp/claude/s/460805242791/scratchpad/render.py"),
        result(1, "rendered"),
        named(2, "Bash", command=r"cat ~/AppData/Local/Temp/claude/s/000049237418/scratchpad/harness/run.js"),
        result(2, "log ok"),
        named(3, "Bash", command=r"cat C:\Users\alice\.claude\projects\demo-proj\session.jsonl"),
        result(3, "ok"),
        say("rendered frames using ./tmp_work/render.py", "ok"),
    ]
    [ex] = build(record(*msgs, source="claude"), rules)
    dumped = json.dumps(ex)
    assert "AppData/Local/Temp/claude" not in dumped
    assert "Opus 5.6" not in dumped
    assert "C:/work/workspace/u01 - demo" in dumped
    assert "./tmp_work/render.py" in dumped
    assert "./tmp_work/harness/run.js" in dumped
    # Turn 3 accessed .claude/projects/ -> marked context-only (not taught)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True, False, True]


def test_protected_model_bypasses_single_step_cap(rules):
    rules["examples"].update(target_tokens=5000, max_single_step_share=0.20, slice_shares={"tool": 1.0})
    topics = ["quantum compiler", "furniture studio", "acoustic synth", "kinetic typography", "orbital mechanics"]
    def mk(idx, turns, model):
        topic = topics[idx]
        msgs = [user(f"build {topic} prototype number {idx} from scratch")]
        for t in range(turns):
            msgs.extend([{"role": "assistant", "content": f"implementing {topic} phase {t} module", "reasoning_content": f"designing {topic} step {t}", "train": True,
                          "tool_calls": [{"id": f"c{idx}_{t}", "type": "function", "function": {"name": "Bash", "arguments": {"command": f"run_{topic.replace(' ', '_')}_{t}"}}}]},
                         {"role": "tool", "tool_call_id": f"c{idx}_{t}", "content": "ok"}])
        return {"messages": msgs, "tools": [], "reasoning_effort": "high",
                "metadata": {"source": "claude", "model": model, "session": f"s{idx}", "weight": 2.0, "slice": "tool", "tokens": 200}}
    pool = [mk(0, 2, "claude-sonnet-5-6"), *[mk(i, 1, "claude-opus-5-6") for i in range(1, 5)]]
    train, val, _ = fr.assemble(pool, rules)
    chosen = train + val
    assert sum(1 for e in chosen if e["metadata"]["model"] == "claude-opus-5-6") == 4


def test_protected_model_resumed_window_keeps_single_turn(rules):
    rules["examples"].update(max_tokens=320, keep_results=1, min_resumed_turns=3)
    msgs = [user("build the full interactive studio page in this repo"), *steps(8, text="word " * 25)]
    rec = record(*msgs, source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"
    exs = build(rec, rules)
    assert len(exs) >= 2
    assert any(sum(1 for m in e["messages"] if m.get("train")) < 3 for e in exs[1:])


def test_long_reasoning_in_context_history_keeps_its_start_and_its_end():
    """#110: #65 cleared it to make room; an empty `<think></think>` before a taught turn is what the model never sees in use."""
    msg = {"role": "assistant", "content": "", "reasoning_content": "The loader fails first. " + "plan " * 200 + "So read loader.py next.",
           "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "Write", "arguments": {"content": "x" * 600}}}]}
    short = fr._shortened(msg, 100)
    thought = short["reasoning_content"]
    assert thought.startswith("The loader fails first.") and thought.endswith("So read loader.py next.") and fr.CUT in thought
    assert len(thought) == 100 + len(fr.CUT)
    assert len(short["tool_calls"][0]["function"]["arguments"]["content"]) < 200
    kept = msg | {"reasoning_content": "short enough"}
    assert fr._shortened(kept, 100)["reasoning_content"] == "short enough"


def test_a_codex_script_with_one_command_becomes_that_command(rules):
    rules["examples"]["max_tokens"] = 200
    script = 'const r = await tools.exec_command({cmd:"git status: {a: 1}",workdir:"C:/x", max_output_tokens:2500});text(r.output)'
    out = "[{'type': 'input_text', 'text': 'Script completed\\nWall time 0.4 seconds\\nOutput:\\n'}, {'type': 'input_text', 'text': 'clean'}]"
    [ex] = build(record(user(), named(1, "exec", input=script), result(1, out), say("done", "ok"), source="codex"), rules)
    f = ex["messages"][1]["tool_calls"][0]["function"]
    assert f == {"name": "exec_command", "arguments": {"cmd": "git status: {a: 1}", "workdir": "C:/x", "max_output_tokens": 2500}}
    assert ex["messages"][2]["content"] == "clean" and ex["messages"][1]["train"]


def test_a_codex_script_that_is_a_program_is_context_only(rules):
    script = "const r = await Promise.all([tools.exec_command({cmd:\"a\"}), tools.exec_command({cmd:\"b\"})])"
    assert [m["content"] for m in taught(build(record(user(), named(1, "exec", input=script), result(1), say("done", "ok"), source="codex"), rules))] == ["done"]


def test_a_short_request_after_other_requests_starts_nothing(rules):
    filler = [m for i in range(20) for m in (call(i, args=json.dumps({"path": f"{i}.py"})), result(i))]
    msgs = [user(), *filler, say("shall I?", "p"), user("go on"), *filler, say("next?", "p"), user("go on"), say("all done", "p")]
    examples = build(record(*msgs), rules)
    assert any(m["content"] == "shall I?" for e in examples for m in e["messages"])
    assert "all done" not in json.dumps(examples)


def test_an_answer_to_a_question_about_an_earlier_talk_is_not_language_data(rules):
    assert build(record(user("why so?"), say("because of the plan"), use="language_only", source="antigravity"), rules) == []
    assert build(record(user("explain how a hash table works here"), say("It maps keys to slots."), use="language_only", source="antigravity"), rules)
    assert build(record(user("explain how a hash table works here"), say("Great question! 🎯 It maps keys."), use="language_only", source="antigravity"), rules) == []


def steps(n, start=0, text="ok"):
    return [m for i in range(start, start + n) for m in (named(i, "Bash", command=f"step{i}"), result(i, text))]


def test_a_long_task_goes_on_in_a_later_example_that_shows_its_earlier_calls(rules):
    rules["examples"].update(max_tokens=700, keep_results=2)
    examples = build(record(user(), *steps(40, text="word " * 90)), rules)
    assert len(examples) > 1
    later = examples[1]["messages"]
    assert later[0]["content"] == "please fix the broken test"
    commands = [c["function"]["arguments"]["command"] for m in later for c in m.get("tool_calls") or []]
    assert commands == [f"step{i}" for i in range(len(commands))]
    first_taught = next(i for i, m in enumerate(later) if m.get("train"))
    results = [m["content"] for m in later[:first_taught] if m["role"] == "tool"]
    assert set(results[:-2]) == {fr.CLEARED} and fr.CLEARED not in results[-2:]
    all_taught = [m["tool_calls"][0]["function"]["arguments"]["command"] for m in taught(examples)]
    assert len(all_taught) == len(set(all_taught)), "a turn is taught once"


def test_a_task_whose_latest_steps_do_not_fit_is_not_continued(rules):
    rules["examples"].update(max_tokens=60, keep_results=2)
    assert len(build(record(user(), *steps(40)), rules)) == 1


def test_a_cleared_result_does_not_count_as_shown(rules):
    rules["examples"].update(max_tokens=500, keep_results=1, min_resumed_turns=1)
    msgs = [user(), named(100, "Read", file_path="a.py"), result(100, "secret line"), *steps(12, text="word " * 30), edit(200, "secret line"), result(200)]
    for e in build(record(*msgs), rules):
        text = json.dumps(e["messages"][:-1])
        assert all("secret line" in text for m in e["messages"] if m.get("train") and "new_string" in json.dumps(m))


def test_two_examples_that_teach_nearly_the_same_are_not_both_taken(rules):
    ask = "Review the diff of the storage module and report every defect you find in it, with file and line"
    other = "Explain how the page cache decides which block leaves first when two sessions compete for memory"
    pool = [dict(e, messages=[user(f"{q} ({i})"), say(f"I looked at it and found case {i}.") | {"train": True}])
            for i, (e, q) in enumerate(zip(_pool(3, "tool"), (ask, ask, other)))]
    rules["examples"]["validation_share"] = 0
    train, _, _ = fr.assemble(pool, rules)
    assert sorted(e["messages"][0]["content"][:7] for e in train) == ["Explain", "Review "]


def test_an_old_call_loses_the_middle_of_a_long_argument():
    m = fr._shortened(named(1, "Write", file_path="a.py", content="s" * 300 + "e" * 300), 100)
    args = m["tool_calls"][0]["function"]["arguments"]
    assert args == {"file_path": "a.py", "content": "s" * 75 + fr.CUT + "e" * 25}


def test_a_very_long_task_goes_on_from_its_request_and_its_latest_steps(rules):
    rules["examples"].update(max_tokens=400, keep_results=2)
    msgs = [user(), *steps(60)]
    examples = build(record(*msgs), rules)
    last = examples[-1]["messages"]
    assert last[0]["content"] == "please fix the broken test" and last[1]["content"] == fr.OMITTED
    commands = [m["tool_calls"][0]["function"]["arguments"]["command"] for m in taught(examples)]
    assert commands == [f"step{i}" for i in range(60)]


def test_after_removed_steps_a_command_on_a_file_that_is_not_in_sight_is_not_taught(rules):
    rules["examples"].update(max_tokens=400, keep_results=2)
    msgs = [user(), named(100, "Bash", command="cat old.py"), result(100), *steps(40),
            named(101, "Bash", command="python old.py"), result(101), named(102, "Bash", command="ls"), result(102, "new.py"),
            named(103, "Bash", command="python new.py"), result(103), *steps(2, 50)]
    commands = [m["tool_calls"][0]["function"]["arguments"]["command"] for m in taught(build(record(*msgs), rules))]
    assert "python new.py" in commands and "python old.py" not in commands and "cat old.py" in commands


def test_a_request_that_fills_the_window_by_itself_is_skipped(rules):
    assert build(record(user("long " * 55), *steps(5)), rules) == []


def test_examples_that_change_and_verify_are_taken_first(rules):
    rules["examples"].update(target_tokens=200, slice_shares={"tool": 1.0}, validation_share=0.0, max_off_share=0.99, action_boost=1000)
    pool = _with_effort(_pool(100, "tool"), "off")
    for i, e in enumerate(pool):
        name, command = ("Edit", "x") if i < 5 else ("Bash", "pytest -q") if i < 10 else ("Bash", f"ls {i}")
        e["messages"] = [user(hashlib.sha512(str(i).encode()).hexdigest()), named(1, name, command=command) | {"train": True}]
    train, _, _ = fr.assemble(pool + _pool(1, "tool"), rules)
    train = [e for e in train if len(e["messages"]) > 1]
    assert len(train) == 19 and sum(e["messages"][1]["tool_calls"][0]["function"]["arguments"]["command"][:2] != "ls" for e in train) == 10


def test_a_long_private_name_is_replaced_even_inside_a_longer_word(rules):
    rules["examples"]["private_names"] = ["CUserssomchaiAppData", "Kit"]
    [ex] = build(record(user("why is CUserssomchaiAppDataLocalTemp here, in my toolKits"), say("a typo", "t")), rules)
    assert "somchai" not in json.dumps(ex) and "toolKits" in json.dumps(ex)


@pytest.mark.parametrize("notice", ["[SYSTEM NOTIFICATION - NOT USER INPUT] a task has ended and you may read its output",
                                    "[handback-send-enforce] Your report has not been delivered, send it now please",
                                    "[Your previous response had no visible output] please go on with the work now",
                                    "# AGENTS.md instructions\n\n<INSTRUCTIONS> be brief and always run the tests",
                                    "<skill>\n<name>impeccable</name> use when the user wants to design",
                                    "Base directory for this skill: C:/skills/x and then a long text about it",
                                    "Goal check-in: «run phase 4» is still active, and evaluation has been deferred for 44 min"])
def test_automatic_messages_are_not_requests(rules, notice):
    rules["examples"]["max_tokens"] = 300
    examples = build(record(user(notice), call(1), result(1), user("now write the release notes"), say("notes", "p")), rules)
    assert [e["messages"][0]["content"] for e in examples] == ["now write the release notes"]


def test_a_codex_result_in_json_shows_only_its_output():
    text = json.dumps({"chunk_id": "a1", "wall_time_seconds": 0.2, "exit_code": 1, "original_token_count": 9, "output": "line 1\r\nno such file"})
    assert fr._tool_text(text) == "exit code: 1\nline 1\nno such file"
    assert fr._tool_text(text.replace('"exit_code": 1', '"exit_code": 0')) == "line 1\nno such file"
    assert fr._tool_text(text[:-7]) == "exit code: 1\nline 1\nno such"


def test_tools_that_only_one_harness_has_are_context(rules):
    rules["examples"]["max_tokens"] = 200
    msgs = [user(), named(1, "js", code="await tab.reload()"), result(1), named(2, "wait", cell_id="9"), result(2), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*msgs, source="codex"), rules))] == ["done"]


def test_a_longer_text_that_ends_with_waiting_is_not_taught(rules):
    rules["examples"]["max_tokens"] = 400
    text = "I have read the core files and the workspace setup. " * 8 + "Waiting for the other three reviews before I give the full report."
    assert len(taught(build(record(user(), call(1), result(1), say(text, "p")), rules))) == 1
    fixed = "The queue lost jobs while waiting for a lock. " + "I changed the order and all 12 tests pass. " * 9
    assert len(taught(build(record(user(), call(1), result(1), say(fixed, "p")), rules))) == 2


def test_turns_after_a_user_image_are_context_only(rules):
    rules["examples"]["max_tokens"] = 300
    msgs = [user("[Image: source: C:/Users/dev/Screenshot.png]"), say("looks broken", "p"), user("now check the logs"), say("all clean", "p")]
    assert [m["content"] for m in taught(build(record(*msgs), rules))] == ["all clean"]


def test_a_waiting_status_before_the_real_answer_is_not_glued_onto_it(rules):
    rules["examples"]["max_tokens"] = 300
    msgs = [user(), say("Waiting for the review subagents to finish.", "p1"), say("Still running the checks.", "p2"), say("All checks passed.", "p3")]
    [m] = taught(build(record(*msgs), rules))
    assert m["content"] == "All checks passed."


def test_handback_without_its_instruction_is_context_only(rules):
    rules["examples"]["max_tokens"] = 300
    plain = [user(), call(1), result(1), named(2, "SubagentHandback", message="All checks passed.")]
    assert [c["function"]["name"] for m in taught(build(record(*plain), rules)) for c in m.get("tool_calls") or []] == ["read"]
    instructed = [user("Finish the check and call SubagentHandback with the report."), call(1), result(1), named(2, "SubagentHandback", message="All checks passed.")]
    assert [c["function"]["name"] for m in taught(build(record(*instructed), rules)) for c in m.get("tool_calls") or []] == ["read", "SubagentHandback"]


def test_thai_prose_inside_handback_from_a_dropped_source_is_rejected(rules):
    rules["examples"]["max_tokens"] = 300
    msgs = [user("Finish and call SubagentHandback."), named(1, "SubagentHandback", message="รีวิวเสร็จแล้ว ผ่านทุกข้อ ไม่มีปัญหาเพิ่มเติม")]
    assert build(record(*msgs, source="claude"), rules) == []


def test_one_message_against_the_policy_does_not_discard_the_other_turns(rules):
    """137 windows were lost because of one Thai report each, most of them only shown as context (#73)."""
    rules["examples"]["max_tokens"] = 400
    msgs = [user("Finish the check and call SubagentHandback with the report."), call(1), result(1),
            named(2, "SubagentHandback", message="รีวิวเสร็จแล้ว ผ่านทุกข้อ"), result(2, "sent"),
            user("now run the full build and report"), named(3, "Bash", command="make all"), result(3), say("The build passed.", "ok")]
    got = [m for m in taught(build(record(*msgs), rules))]
    assert "รีวิว" not in json.dumps(got, ensure_ascii=False)
    assert [c["function"]["name"] for m in got for c in m.get("tool_calls") or []] == ["read", "Bash"]
    assert got[-1]["content"] == "The build passed."


@pytest.mark.parametrize("words", [400, 900])  # over half of the limit, and over the whole limit
def test_a_task_with_a_long_request_goes_on_to_its_last_turn(rules, words):
    """The request alone filled the room for the history, and the rest of the task was skipped (#73)."""
    rules["examples"].update(max_tokens=700, keep_results=2)
    rec = record(user("start " + "word " * words + "finish"), *steps(30, text="word " * 60))
    rec["metadata"]["model"] = "claude-opus-5-5"
    examples = build(rec, rules)
    commands = [c["function"]["arguments"]["command"] for m in taught(examples) for c in m["tool_calls"]]
    assert commands == [f"step{i}" for i in range(30)]
    assert all(count(e["messages"]) <= 700 for e in examples)
    asked = examples[-1]["messages"][0]["content"]
    assert asked.startswith("start word") and asked.endswith("finish") and fr.CUT in asked


def test_a_large_turn_gets_the_room_its_history_would_take(rules):
    """Two complete turns were lost for a few tokens, because the history may fill half of the limit (#73)."""
    rules["examples"].update(max_tokens=700, keep_results=2)
    big = named(90, "Write", file_path="page.html", content="w " * 480)
    rec = record(user(), *steps(12, text="word " * 50), big, result(90), *steps(2, start=20))
    rec["metadata"]["model"] = "claude-opus-5-5"

    def shown(messages, tools=None, effort="high"):  # the template does not show the marks of the builder
        return count([{k: v for k, v in m.items() if k not in ("context_only", "failed", "train")} for m in messages])

    examples = fr.build_examples(rec, rules, shown)
    assert any(c["function"]["name"] == "Write" for m in taught(examples) for c in m.get("tool_calls") or [])
    assert all(shown(e["messages"]) <= 700 for e in examples)


def test_each_turn_is_judged_by_the_model_that_wrote_it(rules):
    """Two sessions went from Opus 5.5 to Fable 5.2, whose 383 turns then lost their thinking and their weight (#74)."""
    rules["examples"]["max_tokens"] = 400
    rec = record(user(), call(0, think="ดูไฟล์ก่อน"), result(0), *[
        m for i in (1, 2, 3) for m in (named(i, "Bash", think=f"รันขั้นที่ {i}", command=f"step{i}") | {"model": "claude-fable-5-2"}, result(i))])
    rec["metadata"].update(model="claude-opus-5-5", model_weight=1.0)
    [ex] = build(rec, rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True, True, True]
    assert ex["metadata"]["model"] == "claude-fable-5-2"
    assert ex["metadata"]["weight"] == fr.norm.get_model_weight("claude", "claude-fable-5-2", rules) > 1.0
    assert not {"model", "context_only", "failed"} & {k for m in ex["messages"] for k in m}


def test_a_context_only_turn_of_the_log_is_shown_and_not_taught(rules):
    rules["examples"]["max_tokens"] = 400
    msgs = [user(), named(1, "Bash", think="the sign reads ホテル", command="make sign") | {"context_only": True}, result(1, "made it"),
            named(2, "Bash", command="make check"), result(2), say("done", "ok")]
    [ex] = build(record(*msgs), rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True, True]
    assert ex["messages"][2]["content"] == "made it" and not any("context_only" in m for m in ex["messages"])


def outcomes_of(rec, rules):
    outcomes = Counter()
    fr.build_examples(rec, rules, count, outcomes=outcomes)
    return outcomes


def test_every_turn_of_a_record_has_one_outcome(rules):
    """Each leak of #72-#74 stayed unseen because no count said which turns are left out, or why (#75)."""
    rules["examples"]["max_tokens"] = 600
    rec = record(user(), call(0), result(0), named(1, "Read", file_path="src/never_named.py"), result(1), named(2, "Bash", think="", command="make"), result(2),
                 say("สวัสดีครับ", "greet"), user("now please list all the files here"), named(3, "Bash", command="ls") | {"model": "claude-fable-5-2"}, result(3),
                 say("w " * 700, "long"))
    assert outcomes_of(rec, rules) == {("m", "taught"): 1, ("m", "guessed_path"): 1, ("m", "no_thinking"): 1, ("m", "policy"): 1,
                                       ("claude-fable-5-2", "taught"): 1, ("m", "over_token_limit"): 1}


def test_a_turn_shown_in_two_examples_is_counted_once(rules):
    rules["examples"].update(max_tokens=700, keep_results=2)
    rec = record(user(), *steps(40, text="word " * 90))
    examples = build(rec, rules)
    assert len(examples) > 1 and sum(m["role"] == "assistant" for e in examples for m in e["messages"]) > 40  # some are shown again
    assert outcomes_of(rec, rules) == {("m", "taught"): 39, ("m", "too_few_turns"): 1} and len(taught(examples)) == 39


def test_a_record_that_gives_no_example_still_has_its_outcomes(rules):
    rec = record(user("why so?"), say("because of the plan"), use="language_only", source="antigravity")
    assert outcomes_of(rec, rules) == {("m", "not_a_task"): 1}


def test_a_turn_cut_from_a_full_window_starts_the_next_one(rules):
    """A teachable turn behind a large untaught one was skipped with it when the tool list did not fit any more (#73)."""
    rules["examples"]["max_tokens"] = 700
    masked = named(1, "Write", file_path="page.html", content="[REDACTED_KEY] " + "w " * 600)
    rec = record(user(), masked, result(1), named(2, "Bash", command="make"), result(2))
    rec["metadata"]["model"] = "claude-opus-5-6"
    examples = fr.build_examples(rec, rules, lambda messages, tools=None, effort="high": count(messages) + (80 if tools else 0))
    assert [c["function"]["name"] for m in taught(examples) for c in m["tool_calls"]] == ["Bash"]


def test_a_too_large_first_turn_does_not_take_the_next_one_with_it(rules):
    """The parts of the window fit without the tool list, so the loop had already passed the small turn (#73)."""
    rules["examples"].update(max_tokens=700, keep_results=2)
    rec = record(user(), *steps(1), named(90, "Write", file_path="page.html", content="w " * 610), result(90), *steps(1, start=5))
    rec["metadata"]["model"] = "claude-opus-5-6"
    examples = fr.build_examples(rec, rules, lambda messages, tools=None, effort="high": count(messages) + (90 if tools else 0))
    assert "step5" in [c["function"]["arguments"].get("command") for m in taught(examples) for c in m["tool_calls"]]


def test_a_request_that_fits_beside_the_latest_steps_is_not_cut(rules):
    rules["examples"].update(max_tokens=700, keep_results=2)
    examples = build(record(user("start " + "word " * 200 + "finish"), *steps(20, text="word " * 25)), rules)
    assert len(examples) > 2 and not any(fr.CUT in e["messages"][0]["content"] for e in examples)


@pytest.mark.parametrize("first, second", [("claude-opus-5-5", "claude-fable-5-2"), ("claude-fable-5-2", "claude-opus-5-5")])
def test_turns_of_two_models_are_not_joined(rules, first, second):
    """Joined, the Thai thinking of Opus 5.5 was taught as if Fable 5.2 had written it (#74)."""
    rules["examples"]["max_tokens"] = 300
    rec = record(user(), say("I will look first.", "ดูไฟล์ก่อน") | {"model": first}, named(1, "Bash", think="List it.", command="ls") | {"model": second}, result(1))
    [ex] = build(rec, rules)
    turns = [m for m in ex["messages"] if m["role"] == "assistant"]
    assert [m["train"] for m in turns] == [False, True] and turns[1]["reasoning_content"] == "List it."


def test_a_context_only_announcement_keeps_the_joined_turn_untaught(rules):
    rec = record(user(), say("The sign is done.", "t") | {"context_only": True}, named(1, "Bash", command="make"), result(1), say("done", "ok"))
    assert [m["content"] for m in taught(build(rec, rules))] == ["done"]


def _run_03_in_process(monkeypatch, rules, log, tmp_path, extra_args=(), expect_ok=True):
    class InProcess:
        def __init__(self, _workers, initializer, initargs):
            initializer(*initargs)
        __enter__, __exit__ = (lambda self: self), (lambda self, *_: None)
        map = staticmethod(lambda fn, rows, chunksize: map(fn, rows))

    for name, value in (("ProcessPoolExecutor", InProcess), ("_rules", lambda _: rules), ("load_rules", lambda _: rules), ("qwen4_counter", lambda _: count)):
        monkeypatch.setattr(fr, name, value)
    monkeypatch.setattr("sys.argv", ["03", str(log), "--tokenizer", str(tmp_path), "--out", str(tmp_path / "out"), *extra_args])
    if not expect_ok:
        fr.main()
        return None
    assert fr.main() == 0
    return json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))


def _write_one_03_log(tmp_path):
    log = tmp_path / "in.jsonl"
    log.write_text(json.dumps(record(user(), call(0), result(0), say("done", "ok") | {"model": "claude-fable-5-2"})) + "\n", encoding="utf-8")
    return log


def test_the_manifest_holds_the_outcomes_per_model(rules, tmp_path, monkeypatch):
    manifest = _run_03_in_process(monkeypatch, rules, _write_one_03_log(tmp_path), tmp_path)
    assert manifest["turn_outcomes"] == {"m": {"taught": 1}, "claude-fable-5-2": {"taught": 1}}
    # #99: which code built the set, and whether that code was as committed
    head = subprocess.run(["git", "-C", str(fr.ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert manifest["code_commit"] == head and len(head) == 40 and manifest["code_dirty"] in (True, False)


def test_v5_2_manifest_records_requested_rubric_version(rules, tmp_path, monkeypatch):
    manifest = _run_03_in_process(
        monkeypatch, rules, _write_one_03_log(tmp_path), tmp_path,
        extra_args=("--rubric-version", "coder-behavior-rubric-v1.12-2026-12-30"),
    )
    assert manifest["rubric_version"] == "coder-behavior-rubric-v1.12-2026-12-30"
    assert manifest["rubric_document"]["sha256"] and len(manifest["rubric_document"]["sha256"]) == 64
    assert manifest["behavior_tags_missing_selected"] == 1


def test_v5_2_require_rubric_metadata_fails_closed_without_tags_or_version(rules, tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        _run_03_in_process(
            monkeypatch, rules, _write_one_03_log(tmp_path), tmp_path,
            extra_args=("--rubric-version", "coder-behavior-rubric-v1.12-2026-12-30", "--require-rubric-metadata"),
            expect_ok=False,
        )


def test_v5_2_resolve_rubric_version_prefers_explicit_and_derives_a_single_selected_version():
    one = [{"metadata": {"rubric_version": "coder-behavior-rubric-v1.12-2026-12-30"}}]
    assert fr.resolve_rubric_version(one) == ("coder-behavior-rubric-v1.12-2026-12-30", ["coder-behavior-rubric-v1.12-2026-12-30"])
    assert fr.resolve_rubric_version(one, "coder-behavior-rubric-v1.12-2026-12-30") == (
        "coder-behavior-rubric-v1.12-2026-12-30", ["coder-behavior-rubric-v1.12-2026-12-30"])
    with pytest.raises(ValueError):
        fr.resolve_rubric_version(one, "explicit-version")
    with pytest.raises(ValueError):
        fr.resolve_rubric_version([], "unknown-version")
    assert fr.resolve_rubric_version([{"metadata": {}}]) == (None, [])
    mixed = [{"metadata": {"rubric_version": "a"}}, {"metadata": {"rubric_version": "b"}}]
    with pytest.raises(ValueError):
        fr.resolve_rubric_version(mixed)


def test_v5_2_validate_rubric_metadata_counts_invalid_or_missing_fields():
    good = {"metadata": {
        "behavior_tags": ["B17"], "primary_behavior": "B17", "keep_reason": "r",
        "evidence_spans": ["msg1"], "rubric_version": fr.RUBRIC_VERSION,
    }}
    invalid_tags = {"metadata": {"behavior_tags": ["B44"], "primary_behavior": "B17"}}
    wrong_primary = {"metadata": {
        "behavior_tags": ["B17"], "primary_behavior": "B20", "keep_reason": "r",
        "evidence_spans": ["msg1"], "rubric_version": "old-version",
    }}
    counts = fr.validate_rubric_metadata([good, invalid_tags, wrong_primary], expected_version=fr.RUBRIC_VERSION)
    assert counts["behavior_tags_invalid_selected"] == 1
    assert counts["primary_behavior_invalid_selected"] == 1
    assert counts["keep_reason_missing_selected"] == 1
    assert counts["evidence_spans_missing_selected"] == 1
    assert counts["rubric_version_missing_selected"] == 1
    assert counts["rubric_version_mismatch_selected"] == 1


def test_only_a_changed_file_of_the_code_that_builds_a_set_makes_it_dirty(tmp_path):
    """A note of the memory vault that differs from its commit says nothing about the set (#99)."""
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)
    for name in ("scripts/build.py", "docs/note.md"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("one\n", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "first")
    (tmp_path / "docs/note.md").write_text("two\n", encoding="utf-8")
    assert fr.describe_code(tmp_path)["code_dirty"] is False
    (tmp_path / "scripts/build.py").write_text("two\n", encoding="utf-8")
    assert fr.describe_code(tmp_path)["code_dirty"] is True


def test_a_build_on_a_machine_without_git_still_writes_its_manifest(monkeypatch):
    def no_git(*_args, **_kwargs):
        raise FileNotFoundError("git")
    monkeypatch.setattr(fr.subprocess, "run", no_git)
    assert fr.describe_code() == {"code_commit": None, "code_dirty": None}


def test_a_turn_before_any_request_was_not_reached(rules):
    assert outcomes_of(record(call(0), result(0), user(), say("done", "ok")), rules) == {("m", "not_reached"): 1, ("m", "taught"): 1}


def test_opus_5_5_is_a_protected_teacher_without_the_right_to_write_thai(rules):
    """Developer, 2026-12-26: all of a long task of Fable 5.2, Opus 5.6 and Opus 5.5 is used, however long it is (#73)."""
    rules["examples"].update(max_tokens=700, max_session_share=0.0001, target_tokens=100000, max_examples_per_prompt=1, max_overlap=1.0)
    rec = record(user(), *steps(40, text="word " * 90))
    rec["metadata"]["model"] = "claude-opus-5-5"
    pool = build(rec, rules)
    train, val, _ = fr.assemble(pool, rules)
    assert len(pool) > 2 and len(train + val) == len(pool)
    assert fr.norm.should_drop_thai_prose("claude", "เสร็จแล้ว", rules, model="claude-opus-5-5")


def test_teacher_model_signatures_are_stripped(rules):
    rules["examples"]["max_tokens"] = 300
    cmd = (
        "git commit -m 'fix: bug\n\n"
        "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
        "Claude-Session: https://claude.ai/code/session_01CwrtSHuAJPYfyeLDcykmdP'\n"
    )
    pr = "Done.\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"
    [ex] = build(record(user("commit and open PR"), named(1, "Bash", command=cmd), result(1), say(pr, "p")), rules)
    dumped = json.dumps(ex, ensure_ascii=False)
    assert "Co-Authored-By" not in dumped and "Claude-Session" not in dumped and "Generated with" not in dumped
    assert "fix: bug" in dumped and "Done." in dumped


def test_encrypted_fernet_blobs_in_calls_are_context_only(rules):
    rules["examples"]["max_tokens"] = 300
    blob = "gAAAAABqqrA8MNd7JhkKbX7ryQeqpIhaXyPamfkFmDYmvVVINnJ8sn7373v87E3rDpozkiwWG1ki-bL5AJO=="
    msgs = [user(), named(1, "send_message", target="/root", message=blob), result(1), say("done", "p")]
    assert [m["content"] for m in taught(build(record(*msgs, source="codex"), rules))] == ["done"]


@pytest.mark.parametrize("notice", [
    "The coordinator sent a message while you were working: finish the audit now",
    "[Usage limit reached; try again later]",
    "Your claude.ai usage limit has reset. Continue the task you were working on when the limit was reached; do not repeat work that is already complete.",
    "Something went wrong while you were working. Please continue from where you left off.",
    "A session-scoped Stop hook is now active with condition: finish the audit",
    "Output token limit hit. Resume directly — no apology, no recap of what you were doing.",
    "[Earlier usage-limit notes no longer apply. Continue working normally. Don't mention this to the user.]",
    "Comments on artifact URI: file:///C:/Users/dev/plan.md\n<USER_REQUEST>\n</USER_REQUEST>",
    "Continue if you have next steps, or stop and ask for clarification.",
    "/compact",
    "/clear",
    "  /reset  ",
    "/new",
])
def test_new_harness_notices_and_slash_commands_are_not_requests(rules, notice):
    rules["examples"]["max_tokens"] = 300
    examples = build(record(user(notice), call(1), result(1), user("now write the release notes"), say("notes", "p")), rules)
    assert [e["messages"][0]["content"] for e in examples] == ["now write the release notes"]


@pytest.mark.parametrize("notice", [
    "Your claude.ai usage limit has reset. Continue the task you were working on when the limit was reached; do not repeat work that is already complete.",
    "A session-scoped Stop hook is now active with condition: finish the audit",
    "Output token limit hit. Resume directly — no apology, no recap of what you were doing.",
    "Something went wrong while you were working. Please try again.",
    "[Earlier usage-limit notes no longer apply; continue normally.]",
])
def test_control_notice_mid_history_is_stripped_from_history(rules, notice):
    """A control message inside history must not remain as a history witness (#141, #148)."""
    rules["examples"]["max_tokens"] = 300
    examples = build(record(user("fix the parser"), call(1), result(1), user(notice), call(2), result(2), say("fixed", "p")), rules)
    assert examples
    dumped = json.dumps(examples, ensure_ascii=False)
    assert notice[:35] not in dumped


def test_local_command_control_messages_are_stripped_from_history(rules):
    rules["examples"]["max_tokens"] = 300
    messages = (
        user("fix the parser"), call(1), result(1),
        user("<local-command-caveat>The command below was run directly in Claude Code, not sent to you as a request.</local-command-caveat>"),
        user("<command-name>/compact</command-name> <command-message>compact</command-message> <command-args></command-args>"),
        user("<local-command-stdout>Compacted</local-command-stdout>"),
        call(2), result(2), say("fixed", "p"),
    )
    examples = build(record(*messages), rules)
    assert examples
    dumped = json.dumps(examples, ensure_ascii=False)
    assert "local-command" not in dumped and "/compact" not in dumped


def test_legacy_corrupted_url_fragments_are_repaired(rules):
    rename = fr._pseudonyms("session", rules)
    assert rename("see http<REPO>.com/Slow-Inc/MinosFT") == "see https://github.com/Slow-Inc/MinosFT"
    assert rename("see http<REPO>.githubassets.com/a") == "see https://github.githubassets.com/a"
    assert rename("see ttp<REPO>.com/Slow-Inc/MinosFT") == "see https://github.com/Slow-Inc/MinosFT"
    assert rename("see tp<REPO>.com/x") == "see https://github.com/x"
    assert rename("see p<REPO>.com/x") == "see https://github.com/x"
    assert rename("see ttp<REPO>.githubassets.com/a") == "see https://github.githubassets.com/a"
    assert rename("see httpD:/projects.com/Slow-Inc/MinosFT") == "see https://github.com/Slow-Inc/MinosFT"
    assert rename("see tpD:/projects.com/x") == "see https://github.com/x"
    assert rename("see ttpC:/work.com/x") == "see https://github.com/x"
    assert rename("see D:/projects/workspace/file.py") == "see D:/projects/workspace/file.py"


@pytest.mark.parametrize("notice", [
    "A session-scoped Stop hook is now active with condition: finish the audit",
    "Output token limit hit. Resume directly — no apology, no recap of what you were doing.",
    "Something went wrong while you were working. Please try again.",
    "[Earlier usage-limit notes no longer apply; continue normally.]",
])
def test_harness_control_notices_are_stripped_from_history(rules, notice):
    """Harness control anchors and punctuation variants must not stay as history witnesses (#141, #148)."""
    rules["examples"]["max_tokens"] = 300
    examples = build(record(user(notice), call(1), result(1), user("now write the release notes"), say("notes", "p")), rules)
    assert examples
    dumped = json.dumps(examples, ensure_ascii=False)
    assert notice[:35] not in dumped


@pytest.mark.parametrize("prompt, source", [
    ("You are an external CLI agent operating through the PAL MCP server inside the workspace.", "antigravity"),
    ("OpenClink handoff: review the repository state carefully.", "codex"),
    ("=== CONVERSATION HISTORY (CONTINUATION) ===\nEarlier turn details here.", "codex"),
    ("You are the Codex CLI code reviewer operating in read-only mode.", "codex"),
])
def test_briefs_from_an_orchestrating_agent_are_kept_as_subagent_work(rules, prompt, source):
    """#25: a clink-delegated run is the same kind of data as a native subagent run."""
    rules["examples"]["max_tokens"] = 300
    assert build(record(user(prompt), say("ok", "p"), source=source), rules) != []


@pytest.mark.parametrize("prompt, source", [
    ("You are the planning agent operating through the PAL MCP server on this task.", "antigravity"),
    ("Edit bench_edit.py in the scratchpad directory.", "codex"),
    ("Reply with exactly: STDIN_OK", "codex"),
    ("A tank holds 12 litres. Pour more until it holds 20 litres.", "qwen4-self"),
])
def test_wrapper_probe_and_ambiguous_tank_examples_are_dropped(rules, prompt, source):
    rules["examples"]["max_tokens"] = 300
    assert build(record(user(prompt), say("ok", "p"), source=source), rules) == []


def test_claude_only_tools_are_context_only(rules):
    rules["examples"]["max_tokens"] = 300
    for tool_name in ("ToolSearch", "Monitor", "TaskStop", "PushNotification", "SendMessage",
                      "mcp__claude-in-chrome__computer", "mcp__office__doc_find_replace"):
        msgs = [user(), named(1, tool_name, target="main"), result(1), say("done", "ok")]
        assert [m["content"] for m in taught(build(record(*msgs, source="claude"), rules))] == ["done"], tool_name


def test_catalog_excludes_failed_claude_only_and_mcp_tools(tmp_path: Path, rules):
    rec = record(
        user(),
        named(1, "mcp__claude-in-chrome__computer", action="click"),
        result(1, "ok"),
        named(2, "ToolSearch", query="select:Read"),
        result(2, "ok"),
        named(3, "Bash", command="ls"),
        result(3, "ok"),
        source="claude",
    )
    p = tmp_path / "in.jsonl"
    p.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    cat = fr._catalog([p], 12, rules)
    assert list(cat["claude"].keys()) == ["Bash"]


@pytest.mark.parametrize("cmd", [
    "until test -f ready; do sleep 5; done",
    "while true; do sleep 2; cat out.log; done",
    "sleep 10; tail -n 20 out.log",
    "sleep 3 && cat out.log",
    "echo ok",
])
def test_polling_loops_and_idle_echo_are_context_only(rules, cmd):
    rules["examples"]["max_tokens"] = 300
    msgs = [user(), named(1, "Bash", command=cmd), result(1), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*msgs), rules))] == ["done"], cmd


@pytest.mark.parametrize("path", [
    "C:/Users/dev/.claude/projects/repo-x/memory/notes.md",
    "C:\\Users\\dev\\.claude\\projects\\repo-x\\tool-results\\call_1.txt",
])
def test_claude_internal_memory_and_tool_results_paths_are_context_only(rules, path):
    rules["examples"]["max_tokens"] = 300
    msgs = [user(f"check {path}"), named(1, "Read", file_path=path), result(1, "content"), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*msgs, source="claude"), rules))] == ["done"], path


def test_turns_after_cleared_view_image_are_context_only(rules):
    rules["examples"]["max_tokens"] = 300
    msgs = [user("check the layout"), named(1, "view_image", path="a.png"), result(1, fr.CLEARED),
            say("All 74 images look clean.", "checked"), user("now write the release notes"), say("notes", "p")]
    assert [m["content"] for m in taught(build(record(*msgs, source="codex"), rules))] == ["", "notes"]


@pytest.mark.parametrize("text", [
    "จากรูปพบว่าปุ่มไม่แสดง",
    "ในภาพนี้มีข้อความทับกัน",
    "Visual inspection reveals a shifted border.",
    "Formulate options indicate a dark dropdown.",
])
def test_silent_missing_image_claims_are_context_only(rules, text):
    rules["examples"]["max_tokens"] = 300
    msgs = [user("check the layout"), call(1), result(1, "html"), say(text, "p"),
            user("now write the release notes"), say("notes", "p")]
    assert [m["content"] for m in taught(build(record(*msgs, source="antigravity"), rules))] == ["", "notes"], text


@pytest.mark.parametrize("err", [
    "PreToolUse:Bash hook error: blocked by policy",
    "Command is too complex to verify that it stays inside the worktree",
])
def test_hook_errors_are_recognized_as_failures(rules, err):
    rules["examples"]["max_tokens"] = 300
    [ex] = build(record(user(), call(0), result(0, err), call(1), result(1), say("done", "t")), rules)
    assert ex["metadata"]["slice"] == "recovery"
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True, True]


def test_double_drive_file_uri_is_normalized(rules):
    rules["examples"]["max_tokens"] = 300
    [ex] = build(record(user("see file:///C:C:/Users/dev/app.py"), say("opened file:///D:D:/src/x.py", "p")), rules)
    dumped = json.dumps(ex)
    assert "file:///C:C:/" not in dumped and "file:///D:D:/" not in dumped
    assert "file:///C:/Users/dev/app.py" in dumped and "file:///D:/src/x.py" in dumped


def test_regex_cleaning_and_weak_turn_checks_are_fast_on_long_non_matching_text(rules):
    import time
    big = "a" * 50_000
    cmd = ("while true; " * 2_000) + "x" * 20_000
    path = "C:/Users/dev/.claude/projects/" + ("x" * 50_000)
    hide = lambda s: s
    t0 = time.perf_counter()
    fr._clean(say(big, "p"), "claude", rules, hide, [])
    fr._mark_weak_turns([
        user(big),
        named(1, "Bash", command=cmd),
        result(1, big),
        named(2, "Read", file_path=path),
        result(2, big),
    ])
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.1, f"regex scan took {elapsed:.3f}s on 50k-char non-matching text"


def test_history_binary_search_keeps_largest_fitting_suffix_without_mutating_cache(rules):
    rules["examples"].update(max_tokens=450, keep_results=2, min_resumed_turns=2)
    msgs = [user("implement the feature across modules"), *steps(28, text="word " * 18)]
    examples = build(record(*msgs), rules)
    assert len(examples) >= 2
    for ex in examples[1:]:
        assert ex["messages"][0]["content"] == "implement the feature across modules"
        assert ex["messages"][1]["content"] == fr.OMITTED
        assert count(ex["messages"]) <= rules["examples"]["max_tokens"]
        # Ensure cached cleaned dicts never leak internal flags
        assert all("context_only" not in m and "failed" not in m for m in ex["messages"])
    taught_cmds = [m["tool_calls"][0]["function"]["arguments"]["command"] for m in taught(examples)]
    assert len(taught_cmds) == len(set(taught_cmds))
    assert taught_cmds[0] == "step0" and taught_cmds[-1] == "step27"


@pytest.mark.parametrize("notice", [
    "(Re-invocation of /review — the skill instructions were previously loaded; follow them.)",
    "[Earlier usage-limit notes no longer apply; continue normally.]",
])
def test_round2_notices_are_not_requests(rules, notice):
    rules["examples"]["max_tokens"] = 300
    examples = build(record(user(notice), call(1), result(1), user("now write the release notes"), say("notes", "p")), rules)
    assert [e["messages"][0]["content"] for e in examples] == ["now write the release notes"]


@pytest.mark.parametrize("cmd", [
    'cd "C:/Users/dev/.claude/projects/repo-x/memory" && ls',
    "cd /c/Users/dev/.claude/projects/repo-x/memory && echo hi",
    "for i in 1 2 3; do sleep 5; cat out.log; done",
])
def test_claude_internal_path_without_trailing_slash_and_for_sleep_loops_are_context_only(rules, cmd):
    rules["examples"]["max_tokens"] = 300
    msgs = [user(), named(1, "Bash", command=cmd), result(1), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*msgs, source="claude"), rules))] == ["done"], cmd


def test_double_drive_uri_created_by_workspace_pseudonym_is_normalized(rules):
    rules["examples"]["max_tokens"] = 300
    [ex] = build(record(user("check file:///C:<WORKSPACE>/.claude/projects"), say("ok", "p")), rules)
    content = ex["messages"][0]["content"]
    assert "file:///C:C:/" not in content and "file:///C:/Users/" in content


def test_codex_header_before_chunk_id_json_and_empty_braces_are_unwrapped():
    wrapped_chunk = (
        "Script completed\nWall time 1.2 seconds\nOutput:\n"
        + json.dumps({"chunk_id": "4b7760", "wall_time_seconds": 1.2, "exit_code": 0, "output": "SPARK PROFILE\nok"})
    )
    assert fr._tool_text(wrapped_chunk) == "SPARK PROFILE\nok"
    assert fr._tool_text("{}") == "(no output)"


def test_round2_harness_only_tools_are_context_only(rules):
    rules["examples"]["max_tokens"] = 300
    codex_msgs = [user(), named(1, "request_user_input_async", q="ok?"), result(1), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*codex_msgs, source="codex"), rules))] == ["done"]
    claude_msgs = [user(), named(1, "ReadNotifications"), result(1), say("done", "ok")]
    assert [m["content"] for m in taught(build(record(*claude_msgs, source="claude"), rules))] == ["done"]


def test_openai_cites_swarm_links_and_thai_leading_waiting_preamble_are_cleaned(rules):
    rules["examples"]["max_tokens"] = 300
    text = (
        "กำลังตรวจสอบไฟล์ทั้งหมด รอสักครู่ครับ\n"
        "See docs \ue200cite\ue202turn0search1\ue201 and [Open the Swarm UI](sidecar://swarm/abc123)."
    )
    [ex] = build(record(user("summarize the docs"), say(text, "p"), source="antigravity"), rules)
    out = ex["messages"][1]["content"]
    assert "\ue200" not in out and "sidecar://swarm/" not in out
    assert not out.startswith("กำลังตรวจสอบ") and "See docs" in out


def test_inline_teacher_signatures_are_stripped(rules):
    rules["examples"]["max_tokens"] = 300
    cmd = "commit with Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>, Claude-Session: https://claude.ai/code/s1, done"
    [ex] = build(record(user("commit it"), named(1, "Bash", command=cmd), result(1), say("ok *Posted by Gemini 4 Neon*", "p")), rules)
    dumped = json.dumps(ex, ensure_ascii=False)
    assert "Co-Authored-By" not in dumped and "Claude-Session" not in dumped and "Posted by Gemini" not in dumped
    assert "commit with" in dumped and "ok" in dumped


def test_bloated_thinking_before_readonly_call_is_context_only_while_write_is_kept(rules):
    rules["examples"]["max_tokens"] = 4000
    long_think = "Analyzing repository architecture and trade-offs. " * 40  # > 1500 chars
    msgs = [
        user("inspect and update app.py"),
        named(1, "run_command", CommandLine="git log -n 5 --oneline", think=long_think),
        result(1, "abc123 feat"),
        named(2, "read_file", Path="a.py", think=long_think),
        result(2, "x = 1"),
        named(3, "write_file", Path="b.py", Content="x = 2", think=long_think),
        result(3, "ok"),
        say("done", "p"),
    ]
    flags = [m["train"] for m in build(record(*msgs, source="antigravity"), rules)[0]["messages"] if m["role"] == "assistant"]
    assert flags == [False, False, True, True]


def test_protected_model_progressive_thinking_before_readonly_call_is_kept(rules):
    rules["examples"]["max_tokens"] = 4000
    prog_think = "\n\n".join(f"Tracing module_{i} dependency graph and checking invariant_{i} across callers." for i in range(30))
    assert len(prog_think) > 1500
    msgs = [
        user(r"fix bug in C:/work/Opus 5.6/SWE-Bench-Real/s01/app.py"),
        named(1, "Read", file_path="app.py", think=prog_think),
        result(1, "x = 1"),
        say("found root cause", "p"),
    ]
    rec = record(*msgs, source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"
    [ex] = build(rec, rules)
    flags = [m["train"] for m in ex["messages"] if m["role"] == "assistant"]
    assert flags == [True, True]
    assert "SWE-Bench-Real" not in json.dumps(ex)
    assert "C:/work/workspace/s01/app.py" in json.dumps(ex)


def test_gap_window_allows_shell_file_writes_and_normalizes_urlencoded_bench_paths(rules):
    rules["examples"]["max_tokens"] = 600
    window = [
        user("build visual verifier"),
        {"role": "user", "content": fr.OMITTED},
        named(1, "Bash", command="cat > ./tmp_work/sheet.mjs <<'EOF'\nimport x from 'file:///D:/projects/Opus%205.6/Awwwards-Benchmark/a06/index.js';\nEOF", think="write verifier script"),
        result(1, "ok"),
        named(2, "Bash", command="cat unknown_old_file.py", think="read old file"),
        result(2, "content"),
        say("done", "ok"),
    ]
    cleaned = [fr._clean(m, "claude", rules, lambda s: s, []) for m in window]
    fr._mark_weak_turns(cleaned, lambda m: True)
    # Turn 1 (shell write with heredoc) must NOT be flagged failed; Turn 2 (shell read of unseen file in gap window) MUST be flagged failed
    assert not cleaned[2].get("failed")
    assert cleaned[4].get("failed")
    assert "Opus%205.6" not in json.dumps(cleaned)
    assert "file:///D:/projects/workspace/a06/index.js" in json.dumps(cleaned)


def test_paraphrased_restatement_loop_in_long_thinking_is_context_only(rules):
    rules["examples"]["max_tokens"] = 4000
    p1 = " ".join(f"word{i}" for i in range(40))
    p2 = " ".join(f"unique{i}" for i in range(40))
    p3 = " ".join(f"other{i}" for i in range(40))
    filler = "\n\n".join(" ".join(f"mid{k}_{i}" for i in range(35)) for k in range(10))
    loop_think = f"{p1}\n\n{p2}\n\n{filler}\n\n{p3}\n\n{p1}"
    assert len(loop_think) > 2500
    msgs = [user("design the cache"), say("Here is the design.", loop_think),
            user("now write the release notes"), say("notes", "p")]
    assert [m["content"] for m in taught(build(record(*msgs, source="antigravity"), rules))] == ["notes"]


# --examples: examples built elsewhere (thinking backfill, prose with thinking) join the pool (#19)

def built(think="", effort="off", session="s1", slice_="tool", prompt="please fix the broken test"):
    return {"messages": [user(prompt), {**call(0, think), "train": True}, result(0), {**say("done"), "train": True}], "tools": [], "reasoning_effort": effort,
            "metadata": {"source": "claude", "model": "m", "session": session, "slice": slice_, "tokens": 1, "weight": 1.0}}


def test_given_example_replaces_the_pool_example_with_the_same_prompt_and_results(rules):
    pool = [built(), built(prompt="another task entirely, please")]
    merged, counts = fr.merge_examples(pool, [built(think="the test imports a.py, so read it", effort="high")], rules, count)
    assert len(merged) == 2
    assert [e["reasoning_effort"] for e in merged if e["messages"][0]["content"] == "please fix the broken test"] == ["high"]
    assert counts == {"replaced": 1, "added": 0, "duplicate": 0, "over_cap": 0, "invalid": 0, "template_tag": 0, "thinking_not_taught": 0}


def test_given_example_that_rewrites_nothing_in_the_pool_is_added(rules):
    merged, counts = fr.merge_examples([built()], [built(prompt="a task the pool never saw", effort="high")], rules, count)
    assert [e["messages"][0]["content"] for e in merged] == ["please fix the broken test", "a task the pool never saw"]
    assert counts["added"] == 1


def test_second_given_example_for_the_same_prompt_is_left_out(rules):
    first, second = built(think="read a.py first", effort="high"), built(think="a later rewrite", effort="high")
    merged, counts = fr.merge_examples([built()], [first, second], rules, count)
    assert [e["messages"][1]["reasoning_content"] for e in merged] == ["read a.py first"]
    assert (counts["replaced"], counts["duplicate"]) == (1, 1)


def test_given_example_over_the_token_limit_is_dropped_whatever_its_metadata_says(rules):
    long = built(think=" ".join(["reason"] * 80), effort="high")  # says 1 token, counts past max_tokens=60
    merged, counts = fr.merge_examples([built()], [long], rules, count)
    assert [e["reasoning_effort"] for e in merged] == ["off"]
    assert counts["over_cap"] == 1


@pytest.mark.parametrize("spoil", [
    lambda e: e["metadata"].pop("session"),
    lambda e: e["metadata"].pop("weight"),
    lambda e: e.pop("reasoning_effort"),
    lambda e: e["metadata"].update(slice="essay"),
    lambda e: e["messages"][1].pop("train", None) or e["messages"][3].update(train=True),
])
def test_given_row_that_is_not_a_complete_example_is_skipped(rules, spoil):
    bad = built(effort="high")
    spoil(bad)
    merged, counts = fr.merge_examples([built()], [bad], rules, count)
    assert [e["reasoning_effort"] for e in merged] == ["off"]
    assert counts["invalid"] == 1


@pytest.mark.parametrize("spoil", [
    lambda e: e["messages"][1].update(reasoning_content="I keep <think> in mind and read a.py"),
    lambda e: e["messages"][3].update(content="done<|im_end|>"),
])
def test_given_example_with_a_template_tag_in_its_text_keeps_the_pool_example(rules, spoil):
    """A given example skips _clean(), so a literal tag would become a real special token in the labels (#32)."""
    tagged = built(think="read a.py first", effort="high")
    spoil(tagged)
    merged, counts = fr.merge_examples([built()], [tagged], rules, count)
    assert [e["reasoning_effort"] for e in merged] == ["off"]
    assert (counts["template_tag"], counts["replaced"]) == (1, 0)


def test_every_tagged_given_example_is_counted_and_none_claims_its_prompt(rules):
    thinking, content = built(effort="high"), built(effort="high")
    thinking["messages"][1]["reasoning_content"] = "I keep <think> in mind and read a.py"
    content["messages"][3]["content"] = "done<|im_end|>"
    merged, counts = fr.merge_examples([built()], [thinking, content, built(think="read a.py first", effort="high")], rules, count)
    assert (counts["template_tag"], counts["replaced"], counts["duplicate"]) == (2, 1, 0)
    assert [m.get("reasoning_content") for m in merged[0]["messages"] if m["role"] == "assistant"][0] == "read a.py first"


def test_given_example_whose_tool_results_were_trimmed_to_fit_still_replaces_its_original(rules):
    trimmed = built(think="read a.py first", effort="high")
    trimmed["messages"][2]["content"] = "o"  # the salvage step shortens old results to get under max_tokens
    merged, counts = fr.merge_examples([built()], [trimmed], rules, count)
    assert [e["reasoning_effort"] for e in merged] == ["high"]
    assert counts["replaced"] == 1


# Items 2, 3, 4 (#27): multi-step loop selection, tool-free planning protection, slice target recalibration

def _tool_call(i, name, args, think="step"):
    return {"role": "assistant", "content": "", "reasoning_content": think, "train": True,
            "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": args}}]}


def test_loop_weight_prefers_ordered_edit_verify_and_error_fix_verify_and_multistep(rules):
    cfg = rules["examples"]
    edit_then_verify = {
        "messages": [
            user("fix a.py"),
            _tool_call(1, "Edit", {"file_path": "a.py", "old_string": "x", "new_string": "y"}),
            result(1, "ok"),
            _tool_call(2, "Bash", {"command": "pytest tests/test_a.py"}),
            result(2, "1 passed"),
        ],
        "reasoning_effort": "high",
        "metadata": {"weight": 1.0, "slice": "tool", "session": "s1", "tokens": 10},
    }
    verify_then_edit = {
        "messages": [
            user("fix a.py"),
            _tool_call(1, "Bash", {"command": "pytest tests/test_a.py"}),
            result(1, "ok"),
            _tool_call(2, "Edit", {"file_path": "a.py", "old_string": "x", "new_string": "y"}),
            result(2, "ok"),
        ],
        "reasoning_effort": "high",
        "metadata": {"weight": 1.0, "slice": "tool", "session": "s2", "tokens": 10},
    }
    error_fix_verify = {
        "messages": [
            user("fix a.py"),
            _tool_call(1, "Bash", {"command": "pytest tests/test_a.py"}),
            result(1, "FAILED: AssertionError"),
            _tool_call(2, "Edit", {"file_path": "a.py", "old_string": "x", "new_string": "y"}),
            result(2, "ok"),
            _tool_call(3, "Bash", {"command": "pytest tests/test_a.py"}),
            result(3, "1 passed"),
        ],
        "reasoning_effort": "high",
        "metadata": {"weight": 1.0, "slice": "recovery", "session": "s3", "tokens": 10},
    }
    w_ev = fr._example_weight(edit_then_verify, cfg)
    w_ve = fr._example_weight(verify_then_edit, cfg)
    w_efv = fr._example_weight(error_fix_verify, cfg)
    assert w_ev > w_ve
    assert w_efv > w_ev


def _loop_pool(n_plain, n_loops, effort="off", slice_="recovery"):
    """Plain examples that weigh a lot, and loops that weigh almost nothing, so that only an explicit order takes the loops."""
    def ex(i, msgs, weight):
        return {"messages": [user(f"task {i} " + hashlib.sha512(str(i).encode()).hexdigest()), *msgs], "tools": [],
                "reasoning_effort": effort,
                "metadata": {"source": "claude", "model": "m", "session": f"s{i}", "slice": slice_, "tokens": 10, "weight": weight}}
    plain = [ex(i, [_tool_call(1, "Read", {"file_path": f"f{i}.py"}), result(1, "FAILED: no such file"),
                    _tool_call(2, "Read", {"file_path": f"g{i}.py"}), result(2, "ok"),
                    _tool_call(3, "Read", {"file_path": f"h{i}.py"}), result(3, "ok")], 50.0) for i in range(n_plain)]
    loops = [ex(100 + i, [_tool_call(1, "Bash", {"command": "pytest -q"}), result(1, "FAILED: AssertionError"),
                          _tool_call(2, "Edit", {"file_path": "a.py", "old_string": "x", "new_string": "y"}), result(2, "ok"),
                          _tool_call(3, "Bash", {"command": "pytest -q"}), result(3, "1 passed")], 0.001) for i in range(n_loops)]
    return plain, loops


@pytest.mark.parametrize("effort", ["off", "high"])
def test_loop_examples_are_taken_before_other_examples_of_their_slice(rules, effort):
    """Edit->verify and error->fix->verify are the scarcest steps; a slice target must not fill up before them (#33)."""
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 0.3, "tool": 0.7}, validation_share=0.0,
                             max_off_share=0.99, max_overlap=1.0, max_session_share=0.3, max_single_step_share=1.0, high_pass_share={})
    plain, loops = _loop_pool(20, 3, effort)
    for e in plain + loops:  # one session with room for 3: the high pass, which ignores targets, is bound by this cap
        e["metadata"]["session"] = "one"
    filler = _with_effort(_pool(1, "tool", tokens=10), "high")  # off examples need some high tokens to be allowed in
    train, _, manifest = fr.assemble(plain + loops + filler, rules)
    picked = {e["messages"][0]["content"] for e in train}
    assert {e["messages"][0]["content"] for e in loops} <= picked
    assert (manifest["selected"]["error_fix_verify"], manifest["selected"]["edit_verify"]) == (3, 3)


def test_examples_with_thinking_leave_room_in_a_slice_that_bounds_them(rules):
    """Most reactions to a failed call have no recorded thinking; a slice the thinking examples fill teaches none of them (#41)."""
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 1.0}, validation_share=0.0, max_off_share=0.99,
                             max_overlap=1.0, max_session_share=10, max_single_step_share=1.0, high_pass_share={"recovery": 0.5})
    thinking, _ = _loop_pool(20, 0, "high")
    _, loops = _loop_pool(0, 5, "off")
    train, _, manifest = fr.assemble(thinking + loops, rules)
    assert sum(e["metadata"]["tokens"] for e in train if e["reasoning_effort"] == "high") == 50
    assert {e["messages"][0]["content"] for e in loops} <= {e["messages"][0]["content"] for e in train}
    assert manifest["selected"]["error_fix_verify"] == 5


def test_a_bounded_slice_refills_from_its_thinking_examples_when_the_others_run_out(rules):
    """The bound makes room for examples without thinking; it must not leave the slice short when there are too few (#41)."""
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 1.0}, validation_share=0.0, max_off_share=0.99,
                             max_overlap=1.0, max_session_share=10, max_single_step_share=1.0, high_pass_share={"recovery": 0.5})
    thinking, _ = _loop_pool(20, 0, "high")
    _, loops = _loop_pool(0, 1, "off")
    train, _, manifest = fr.assemble(thinking + loops, rules)
    assert manifest["slices"]["recovery"]["short_by"] == 0 and len(train) == 10
    assert {e["messages"][0]["content"] for e in loops} <= {e["messages"][0]["content"] for e in train}


def test_the_bound_of_one_slice_does_not_end_the_thinking_pass_of_another(rules):
    rules["examples"].update(target_tokens=100, slice_shares={"recovery": 0.5, "tool": 0.5}, validation_share=0.0, max_off_share=0.99,
                             max_overlap=1.0, max_session_share=10, max_single_step_share=1.0, high_pass_share={"recovery": 0.2})
    recovery, _ = _loop_pool(8, 0, "high")
    tool = _with_effort(_pool(8, "tool", tokens=10), "high")
    pool = [e for pair in zip(recovery, tool) for e in pair]
    train, _, _ = fr.assemble(pool, rules)
    assert sum(e["metadata"]["slice"] == "tool" for e in train) == 8


def test_density_orders_only_the_slices_that_have_a_bound(rules):
    """Elsewhere the weighted order stands: a short example must not win only because it is short (#41)."""
    rules["examples"].update(target_tokens=60, slice_shares={"recovery": 1.0}, validation_share=0.0, max_off_share=0.99,
                             max_overlap=1.0, max_session_share=0.5, max_single_step_share=1.0, high_pass_share={})
    heavy, _ = _loop_pool(3, 0, "high")
    light, _ = _loop_pool(3, 0, "high")
    for i, e in enumerate(light):
        e["messages"][0] = user(f"light {i} " + hashlib.sha512(f"l{i}".encode()).hexdigest())
        e["metadata"].update(tokens=9, weight=0.001)
    for e in heavy + light:
        e["metadata"]["session"] = "one"  # room for three
    train, _, _ = fr.assemble(heavy + light, rules)
    assert {e["messages"][0]["content"] for e in train} == {e["messages"][0]["content"] for e in heavy}


@pytest.mark.parametrize("share", [-0.1, 1.5])
def test_a_bound_outside_zero_to_one_is_refused(rules, share):
    rules["examples"].update(slice_shares={"recovery": 1.0}, high_pass_share={"recovery": share})
    with pytest.raises(ValueError, match="high_pass_share"):
        fr.assemble([], rules)


@pytest.mark.parametrize("effort", ["off", "high"])
def test_reactions_to_a_failure_are_taken_densest_first(rules, effort):
    """Within a slice target, the examples with the most post-error turns per token teach the most recovery (#41)."""
    rules["examples"].update(target_tokens=60, slice_shares={"recovery": 0.5, "tool": 0.5}, validation_share=0.0, max_off_share=0.99,
                             max_overlap=1.0, max_session_share=10, max_single_step_share=1.0, high_pass_share={"recovery": 1.0})
    sparse, _ = _loop_pool(6, 0, effort)  # one reaction in 10 tokens, heavy weight
    dense, _ = _loop_pool(3, 0, effort)
    for i, e in enumerate(dense):  # two reactions in 10 tokens, almost no weight
        e["messages"] = [user(f"dense {i} " + hashlib.sha512(f"d{i}".encode()).hexdigest()),
                         _tool_call(1, "Read", {"file_path": f"a{i}.py"}), result(1, "FAILED: no such file"),
                         _tool_call(2, "Read", {"file_path": f"b{i}.py"}), result(2, "FAILED: no such file"),
                         _tool_call(3, "Read", {"file_path": f"c{i}.py"}), result(3, "ok")]
        e["metadata"].update(session=f"d{i}", weight=0.001)
    filler = _with_effort(_pool(3, "tool", tokens=10), "high")
    train, _, _ = fr.assemble(sparse + dense + filler, rules)
    recovery = [e for e in train if e["metadata"]["slice"] == "recovery"]
    assert {e["messages"][0]["content"] for e in recovery} == {e["messages"][0]["content"] for e in dense}


def test_manifest_counts_the_loops_and_post_error_turns_it_selected(rules):
    rules["examples"].update(target_tokens=1000, slice_shares={"recovery": 1.0}, validation_share=0.0, max_overlap=1.0,
                             max_session_share=10)
    plain, loops = _loop_pool(2, 1, "high")
    _, _, manifest = fr.assemble(plain + loops, rules)
    assert manifest["selected"] == {"edit_verify": 1, "error_fix_verify": 1, "post_error_turns": 3, "taught_turns": 9,
                                    "largest_same_prompt": 1, "thinking_turns": 9, "thinking_large_writes": 0}


def test_manifest_counts_the_turns_that_think_and_then_write_a_large_file(rules):
    """The base model thinks longest before a large write (#47); the build reports how many such turns it teaches."""
    rules["examples"].update(target_tokens=1000, slice_shares={"tool": 1.0}, validation_share=0.0, max_overlap=1.0,
                             max_session_share=10, max_off_share=0.99)
    def ex(i, effort, size):
        return {"messages": [user(f"build {i} " + hashlib.sha512(str(i).encode()).hexdigest()),
                             _tool_call(1, "Write", {"file_path": "a.html", "content": "x" * size}), result(1, "ok"),
                             _tool_call(2, "Bash", {"command": "pytest -q"}), result(2, "1 passed")],
                "tools": [], "reasoning_effort": effort,
                "metadata": {"source": "claude", "model": "m", "session": f"s{i}", "slice": "tool", "tokens": 10, "weight": 1.0}}
    _, _, manifest = fr.assemble([ex(0, "high", 5000), ex(1, "high", 100), ex(2, "off", 5000)], rules)
    assert (manifest["selected"]["thinking_turns"], manifest["selected"]["thinking_large_writes"]) == (4, 1)


def test_assemble_caps_single_step_examples_in_tool_slices_without_capping_trivial(rules):
    rules["examples"]["target_tokens"] = 1000
    rules["examples"]["max_off_share"] = 0.5
    rules["examples"]["max_single_step_share"] = 0.25
    rules["examples"]["max_overlap"] = 1.0
    rules["examples"]["validation_share"] = 0.0
    pool = []
    # 10 single-step tool examples (high effort) + 4 multi-step tool examples (high effort)
    for i in range(10):
        pool.append({
            "messages": [user(f"single task number {i} with distinct words"), {**call(i, "think"), "train": True}],
            "tools": [], "reasoning_effort": "high",
            "metadata": {"source": "claude", "model": "m", "session": f"ss{i}", "slice": "tool", "tokens": 20, "weight": 1.0},
        })
    for i in range(4):
        pool.append({
            "messages": [
                user(f"multi step workflow number {i} with distinct words"),
                _tool_call(i * 10 + 1, "Edit", {"file_path": f"f{i}.py"}),
                result(i * 10 + 1, "ok"),
                _tool_call(i * 10 + 2, "Bash", {"command": f"pytest f{i}.py"}),
                result(i * 10 + 2, "1 passed"),
            ],
            "tools": [], "reasoning_effort": "high",
            "metadata": {"source": "claude", "model": "m", "session": f"ms{i}", "slice": "tool", "tokens": 20, "weight": 1.0},
        })
    # 4 single-step trivial examples (inherently 1-step, must NOT be capped by max_single_step_share)
    for i in range(4):
        pool.append({
            "messages": [user(f"what is term {i}?"), {**say(f"answer {i}", ""), "train": True}],
            "tools": [], "reasoning_effort": "off",
            "metadata": {"source": "gemini_enterprise", "model": "m", "session": f"tr{i}", "slice": "trivial", "tokens": 10, "weight": 1.0},
        })
    train, val, manifest = fr.assemble(pool, rules)
    tool_picked = [e for e in train + val if e["metadata"]["slice"] == "tool"]
    single_picked = [e for e in tool_picked if fr._taught_turn_count(e) <= 1]
    assert len(tool_picked) >= 4
    assert len(single_picked) / len(tool_picked) <= 0.35  # capped near 0.25 (e.g. 1 of 5)
    trivial_picked = [e for e in train + val if e["metadata"]["slice"] == "trivial"]
    assert len(trivial_picked) == 4


def test_tool_free_gemini_enterprise_long_planning_routes_to_planning_slice(rules):
    rules["examples"]["max_tokens"] = 1000
    long_plan_think = "Analyze trade-offs and phased rollout steps. " * 25  # > 600 chars
    ent_plan = record(user("Design a phased migration for webhook ingestion in our monorepo"),
                      say("Start with an inbox queue.", long_plan_think),
                      source="gemini_enterprise", use="full")
    math_reason = record(user("Prove that the sum of two odd integers is even"),
                         say("2a+1 + 2b+1 = 2(a+b+1).", long_plan_think),
                         source="qwen4-self", use="full")
    [ent_ex] = build(ent_plan, rules)
    [math_ex] = build(math_reason, rules)
    assert ent_ex["metadata"]["slice"] == "planning"
    assert math_ex["metadata"]["slice"] == "reasoning"


def test_slice_min_examples_recalibration_in_config_and_manifest():
    cfg = RULES["examples"]
    assert cfg["slice_min_examples"]["trivial"] >= 300
    assert cfg["slice_min_examples"]["language"] >= 300
    assert cfg["slice_shares"]["reasoning"] <= 0.05
    assert cfg["slice_shares"]["tool"] >= 0.45
    assert cfg["slice_shares"]["recovery"] >= 0.25
    assert abs(sum(cfg["slice_shares"].values()) - 1.0) < 1e-6

    r = json.loads(json.dumps(RULES))
    r["examples"].update(target_tokens=1000, max_off_share=0.5, max_session_share=1.0, max_overlap=1.0, validation_share=0.0,
                         min_taught_chars_per_token=0, thinking_models=None)  # the token counts and the model below are made up
    r["examples"]["slice_min_examples"] = {"trivial": 3, "language": 2}
    pool = [
        {"messages": [user("high think anchor"), _tool_call(1, "Edit", {"file_path": "a.py"})],
         "tools": [], "reasoning_effort": "high",
         "metadata": {"source": "antigravity", "model": "m", "session": "h1", "slice": "tool", "tokens": 200, "weight": 1.0}},
    ] + [
        {"messages": [user(f"trivial q {i}"), {**say(f"short a {i}"), "train": True}],
         "tools": [], "reasoning_effort": "off",
         "metadata": {"source": "gemini_enterprise", "model": "m", "session": f"t{i}", "slice": "trivial", "tokens": 5, "weight": 1.0}}
        for i in range(4)
    ]
    _, _, manifest = fr.assemble(pool, r)
    assert manifest["slices"]["trivial"]["min_examples"] == 3
    assert manifest["slices"]["trivial"]["examples_short_by"] == 0
    assert manifest["slices"]["language"]["min_examples"] == 2
    assert manifest["slices"]["language"]["examples_short_by"] == 2


def test_build_inputs_are_described_with_kind_size_and_time(tmp_path):
    """#23: a manifest says what it was built from."""
    import os
    sessions, given = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    sessions.write_text("12345", encoding="utf-8")
    given.write_text("1", encoding="utf-8")
    os.utime(sessions, (0, 86400))  # 1970-01-02T00:00:00Z
    got = fr.describe_inputs([sessions], [given])
    assert [(d["path"], d["kind"], d["bytes"]) for d in got] == [(str(sessions), "sessions", 5), (str(given), "examples", 1)]
    assert got[0]["modified_utc"] == "1970-01-02T00:00:00Z"


def test_assemble_caps_duplicate_opening_prompts_and_keeps_out_of_both_splits(rules):
    """#40: cap examples sharing the same opening user prompt (non-protected models) and keep them in a single split.

    Since #80 the cap is for examples without tools; a tool-use example is limited per session.
    """
    rules["examples"].update(
        target_tokens=5000, slice_shares={"language": 1.0}, max_off_share=0.5, max_session_share=1.0,
        max_overlap=1.0, validation_share=0.5, max_examples_per_prompt=4,
    )
    pool = [
        {
            "messages": [
                user("Build the exact same repeated prompt across many windows"),
                {**say(f"answer {i}", f"unique step {i} reasoning"), "train": True},
            ],
            "tools": [], "reasoning_effort": "high",
            "metadata": {"source": "claude", "model": "claude-sonnet-5-6", "session": f"s{i}", "slice": "language", "tokens": 50, "weight": 1.0},
        }
        for i in range(10)
    ]
    train, val, manifest = fr.assemble(pool, rules)
    assert len(train + val) == 4
    assert manifest["selected"]["largest_same_prompt"] == 4
    # All 4 examples sharing one opening prompt must land in the SAME split (never both train and val)
    assert (len(train) == 4 and len(val) == 0) or (len(train) == 0 and len(val) == 4)


def test_protected_models_keep_all_bypass_session_and_prompt_caps(rules):
    """Fable 5.2 and Opus 5.6 (protected_models) bypass max_session_share and max_examples_per_prompt caps.

    They are under max_examples_per_session (#80): see test_a_session_keeps_only_its_examples_that_teach_most_for_their_size.
    """
    rules["examples"].update(
        target_tokens=1000, max_off_share=0.5, max_session_share=0.10,
        max_overlap=1.0, validation_share=0.0, max_examples_per_prompt=2,
    )
    pool = [
        {
            "messages": [
                user("Same opening prompt in one long Opus 5.6 session"),
                {**call(i, f"distinct phase {i} reasoning"), "train": True},
            ],
            "tools": [], "reasoning_effort": "high",
            "metadata": {"source": "claude", "model": "claude-opus-5-6", "session": "same_sess", "slice": "tool", "tokens": 80, "weight": 3.0},
        }
        for i in range(6)
    ]
    train, val, _ = fr.assemble(pool, rules)
    assert len(train + val) == 6


def test_blind_applies_only_to_immediate_post_image_turn(rules):
    """Reading a screenshot marks the immediate reply context_only, but later coding/build turns in the same task stay trainable."""
    rules["examples"]["max_tokens"] = 600
    msgs = [
        user("Build a landing page and inspect the screenshot"),
        named(1, "Read", file_path="shot.png"),
        result(1, fr.CLEARED),
        named(2, "Edit", file_path="index.html", old_string="h1", new_string="h1 class='hero'"),
        result(2, "ok"),
        named(3, "Bash", command="npm run build"),
        result(3, "dist/index.html built ok"),
        say("Build succeeded.", "verified build"),
    ]
    [ex] = build(record(*msgs, source="claude"), rules)
    assts = [m for m in ex["messages"] if m["role"] == "assistant"]
    # Turn 0 (Read shot.png) -> True; Turn 1 (immediate post-image Edit) -> False; Turn 2 (npm run build) -> True; Turn 3 (final) -> True
    assert [m["train"] for m in assts] == [True, False, True, True]


def test_restated_paragraph_allows_long_progressive_fable_summary():
    """Long showThinkingSummaries (150+ paragraphs >=20 words) with scattered topic overlaps should not trip loop filter,
    while near-exact copies still fail."""
    paras = [" ".join(f"sym_{i}_{w}" for w in range(30)) for i in range(160)]
    # Add 5 local topic-continuation pairs (~0.55 Jaccard, >=25 words each) across 160 paragraphs (below 160 // 10 = 16)
    for k in (10, 40, 70, 100, 130):
        paras[k] = (
            f"Working out vertex diagonal shading across dark corners for smooth voxel lighting transitions "
            f"while calibrating ambient occlusion weights and normal smoothing groups across chunk boundary pass_{k} extra_a_{k} extra_b_{k} extra_c_{k}."
        )
        paras[k + 1] = (
            f"Still working out vertex diagonal shading across dark corners to ensure smooth voxel mesh rendering "
            f"while adjusting ambient occlusion weights and vertex normal blending across chunk boundary pass_{k} extra_d_{k} extra_e_{k} extra_f_{k}."
        )
    thinking = "\n\n".join(paras)
    assert len(thinking) > 10000
    assert fr._has_restated_paragraph(thinking) is False
    # Near-exact duplicate adjacent paragraph still trips the guard
    paras[51] = paras[50]
    assert fr._has_restated_paragraph("\n\n".join(paras)) is True


def test_merge_examples_rejects_disabled_sources_and_denied_models(rules):
    """Prebuilt --examples rows from disabled sources (codex/opencode) or denied models (gpt-*) must not leak into the pool."""
    codex_ex = {
        "messages": [user("fix bug"), {**say("fixed"), "train": True}],
        "tools": [], "reasoning_effort": "off",
        "metadata": {"source": "codex", "model": "gpt-5.6-codex", "session": "c1", "slice": "tool", "tokens": 20, "weight": 1.0},
    }
    denied_model_ex = {
        "messages": [user("fix bug 2"), {**say("fixed 2"), "train": True}],
        "tools": [], "reasoning_effort": "off",
        "metadata": {"source": "claude", "model": "gpt-5.6-sol", "session": "c2", "slice": "tool", "tokens": 20, "weight": 1.0},
    }
    ok_ex = {
        "messages": [user("explain ok"), {**say("clear answer"), "train": True}],
        "tools": [], "reasoning_effort": "off",
        "metadata": {"source": "gemini_enterprise", "model": "gemini-4-neon", "session": "g1", "slice": "language", "tokens": 20, "weight": 1.5},
    }
    merged, counts = fr.merge_examples([], [codex_ex, denied_model_ex, ok_ex], rules, count)
    assert counts["invalid"] == 2
    assert counts["added"] == 1
    assert [e["metadata"]["source"] for e in merged] == ["gemini_enterprise"]


def test_declared_tools_do_not_make_a_short_answer_too_long_to_be_trivial(rules):
    """The 12 tools declared for claude took 1,450 of the 1,500 tokens, which left out every Opus 5.6 anchor (#79)."""
    rules["examples"].update(max_tokens=500, trivial_max_tokens=50)
    catalog = {"claude": {"read": {"path": {"type": "string"}}}}

    def with_tools(messages, tools=None, effort="high"):
        return count(messages) + 100 * len(tools or [])

    [ex] = fr.build_examples(record(user(), say("4")), rules, with_tools, catalog)
    assert ex["metadata"]["slice"] == "trivial"
    assert ex["metadata"]["tokens"] == with_tools(ex["messages"], ex["tools"])


def _pooled(session, i, *, slice_="tool", effort="high", tokens=50, model="claude-sonnet-5-6"):
    """A pool example with one taught turn: a call in a tool-use slice, an answer elsewhere."""
    think = "" if effort == "off" else "check the file before changing it"
    turn = call(i, think) if slice_ in fr.TOOL_SLICES else say(f"answer {i}", think)
    return {"messages": [user(f"request {session} {i}"), {**turn, "train": True}], "tools": [], "reasoning_effort": effort,
            "metadata": {"source": "claude", "model": model, "session": session, "slice": slice_, "tokens": tokens, "weight": 1.0}}


def _dense_rules(rules, **settings):
    rules["examples"].update(target_tokens=100000, slice_shares={"tool": 0.5, "language": 0.5}, max_off_share=0.9, max_overlap=1.0,
                             validation_share=0.0, max_single_step_share=1.0, max_examples_per_prompt=None)
    rules["examples"].update(settings)
    return rules


def _sessions(train, val):
    return sorted(e["metadata"]["session"] for e in train + val)


def test_a_tool_use_example_without_thinking_stays_out_and_a_prose_one_stays_in(rules):
    """#80: thinking before the action is what the set teaches; prose and short answers have none to show."""
    pool = [_pooled("thinks", 1), _pooled("acts", 2, effort="off"), _pooled("prose", 3, slice_="language", effort="off")]
    train, val, manifest = fr.assemble(pool, _dense_rules(rules, tool_slices_need_thinking=True))
    assert _sessions(train, val) == ["prose", "thinks"]
    assert manifest["left_out"]["tool_without_thinking"] == 1
    train, val, _ = fr.assemble(pool, _dense_rules(rules, tool_slices_need_thinking=False))
    assert _sessions(train, val) == ["acts", "prose", "thinks"]


def test_a_tool_use_example_that_teaches_little_for_its_size_stays_out(rules):
    """#80: a long context around one short taught turn costs training time and teaches almost nothing."""
    dense, thin = _pooled("dense", 1, tokens=100), _pooled("thin", 2, tokens=10000)
    prose = _pooled("prose", 3, slice_="language", effort="off", tokens=10000)
    thai = _pooled("thai", 4)
    thai["messages"][1]["tool_calls"][0]["function"]["arguments"] = {"path": "ก.py"}
    dense["messages"][1]["tool_calls"][0]["function"]["arguments"] = {"path": "a.py"}
    assert fr._taught_chars(dense) == 33 + 4 + 16  # the thinking, then "read" and {"path": "a.py"}
    assert fr._taught_chars(thai) == fr._taught_chars(dense)  # one character of Thai counts as one
    # max_off_share: the long prose example needs room, and it shows that the floor is for tool-use examples
    train, val, manifest = fr.assemble([dense, thin, prose], _dense_rules(rules, min_taught_chars_per_token=0.3, max_off_share=0.999))
    assert _sessions(train, val) == ["dense", "prose"]
    assert manifest["left_out"]["teaches_too_little"] == 1


@pytest.mark.parametrize("model", ["claude-sonnet-5-6", "claude-opus-5-6"])
def test_a_session_keeps_only_its_examples_that_teach_most_for_their_size(rules, model):
    """#80: seven sessions held 45% of the tokens; the limit is for every model, a protected one too."""
    long_task = [_pooled("long", i, tokens=tokens, model=model) for i, tokens in enumerate([400, 100, 300, 200])]
    other = _pooled("other", 9, tokens=400, model=model)
    prose = [_pooled("long", 20 + i, slice_="language", effort="off", model=model) for i in range(3)]
    train, val, manifest = fr.assemble(long_task + [other] + prose, _dense_rules(rules, max_examples_per_session=2))
    kept = sorted(e["metadata"]["tokens"] for e in train + val if e["metadata"]["slice"] == "tool" and e["metadata"]["session"] == "long")
    assert kept == [100, 200]  # the same taught turn in fewer tokens teaches more for its size
    assert _sessions(train, val).count("other") == 1
    assert sum(e["metadata"]["slice"] == "language" for e in train + val) == 3  # the limit is for tool-use examples
    assert manifest["left_out"]["over_session_limit"] == 2


def test_the_per_prompt_limit_is_for_examples_without_tools(rules):
    """#80: 28 antigravity sessions with different requests shared a preamble and counted as one prompt."""
    def shared_opening(e):
        e["messages"][0]["content"] = "the same preamble opens every request"
        return e
    work = [shared_opening(_pooled(f"work{i}", i)) for i in range(4)]
    prose = [shared_opening(_pooled(f"prose{i}", 10 + i, slice_="language", effort="off")) for i in range(4)]
    train, val, _ = fr.assemble(work + prose, _dense_rules(rules, max_examples_per_prompt=2))
    slices = Counter(e["metadata"]["slice"] for e in train + val)
    assert slices == {"tool": 4, "language": 2}


def test_the_rules_file_sets_the_three_rules_for_tool_use_examples():
    """#80: the values the 2026-12-26 trial was measured with."""
    cfg = RULES["examples"]
    assert (cfg["tool_slices_need_thinking"], cfg["min_taught_chars_per_token"], cfg["max_examples_per_session"]) == (True, 0.3, 10)


def test_two_requests_that_share_only_a_preamble_are_not_one_prompt(rules):
    """#80: 21 sessions opened with the same 186 characters and went to validation together."""
    preamble = "the harness puts this same paragraph in front of whatever the developer asks for, and it is longer than any short key " * 2
    pool = [_pooled(f"s{i}", i, slice_="language") for i in range(4)]
    for i, e in enumerate(pool):
        e["messages"][0]["content"] = f"{preamble} request number {i}"
    train, _, manifest = fr.assemble(pool, _dense_rules(rules, max_examples_per_prompt=1))
    assert len(train) == 4
    assert manifest["selected"]["largest_same_prompt"] == 1


def test_requests_that_share_only_a_preamble_are_split_like_any_others(rules):
    """#80: the split keeps one request on one side; a shared preamble does not make twelve requests one."""
    preamble = "the harness puts this same paragraph in front of whatever the developer asks for, and it is longer than any short key " * 2
    pool = [_pooled(f"s{i}", i) for i in range(12)]
    for i, e in enumerate(pool):
        e["messages"][0]["content"] = f"{preamble} request number {i}"
    train, val, _ = fr.assemble(pool, _dense_rules(rules, validation_share=0.5))
    assert train and val


def test_one_request_in_several_sessions_stays_on_one_side_of_the_split(rules):
    """#40, for tool-use examples: the per-prompt cap no longer covers them (#80), the split still does."""
    pool = [_pooled(f"s{i}", i) for i in range(12)]
    for e in pool:
        e["messages"][0]["content"] = "run the same benchmark task again"
    train, val, _ = fr.assemble(pool, _dense_rules(rules, validation_share=0.5))
    assert len(train + val) == 12 and (not train or not val)


def test_a_short_private_name_inside_a_pattern_is_replaced(rules):
    """#81: a session that wrote a leak scanner put the user name in a regular expression, after a word boundary."""
    rules["examples"]["private_names"] = ["somch"]
    mask = fr._pseudonyms("s1", rules)
    masked = mask(r"re.compile(r'\bsomch\b', re.I), 'raw_somch': 1, 'sessions/wd_somch_148f.jsonl'")
    assert "somch" not in masked
    assert mask("ribsomch and absomch") == "ribsomch and absomch"  # part of a longer word: not the name


# #86: thinking is taught only from the models in examples.thinking_models; any other model is language data

def by(model, *messages):
    return [m | {"model": model} if m["role"] == "assistant" else m for m in messages]


def test_thinking_of_a_model_outside_thinking_models_is_not_taught(rules):
    rules["examples"]["thinking_models"] = ["claude-*"]
    msgs = [user()] + by("gemini-4-neon-medium", call(0, "a long plan"), result(0), say("fixed", "sum up"))
    examples = build(record(*msgs, source="antigravity"), rules)
    assert [m.get("reasoning_content") for e in examples for m in e["messages"] if m["role"] == "assistant"] == ["", ""]
    assert [e["reasoning_effort"] for e in examples] == ["off"]


def test_a_prose_answer_of_a_model_outside_thinking_models_is_still_taught_without_its_thinking(rules):
    """Gemini 4 is language data: the answer stays, as one written without thinking."""
    rules["examples"]["thinking_models"] = ["claude-*"]
    msgs = [user("what is a cache?")] + by("gemini-4-neon-medium", say("A cache keeps answers that were costly to make.", "explain simply"))
    [ex] = build(record(*msgs, source="antigravity"), rules)
    assert [(m["content"], m["reasoning_content"], m["train"]) for m in ex["messages"][1:]] == [
        ("A cache keeps answers that were costly to make.", "", True)]
    assert (ex["reasoning_effort"], ex["metadata"]["slice"]) == ("off", "trivial")


def test_thinking_of_a_model_in_thinking_models_is_taught_as_before(rules):
    rules["examples"]["thinking_models"] = ["claude-*"]
    msgs = [user()] + by("claude-opus-5-6", call(0, "read it first"), result(0), say("fixed", "the test passes now"))
    [ex] = build(record(*msgs), rules)
    assert [(m["reasoning_content"], m["train"]) for m in ex["messages"] if m["role"] == "assistant"] == [
        ("read it first", True), ("the test passes now", True)]
    assert ex["reasoning_effort"] == "high"


def test_a_turn_left_out_for_its_model_says_so_in_the_outcomes(rules):
    """Not `no_thinking`: the log did record the thinking, the rule does not teach it."""
    rules["examples"].update(thinking_models=["claude-*"], max_tokens=1000)
    msgs = ([user()] + by("claude-opus-5-6", call(0, "read it first"), result(0)) + by("gemini-4-neon-medium", call(1, "a plan", '{"path": "b.py"}'), result(1))
            + by("claude-opus-5-6", say("fixed", "the test passes now")))
    assert outcomes_of(record(*msgs), rules) == {("claude-opus-5-6", "taught"): 2, ("gemini-4-neon-medium", "thinking_not_taught"): 1}


def test_a_tool_use_example_of_a_model_whose_thinking_is_not_taught_stays_out_under_its_own_reason(rules):
    """The model is language data, so its tool use is not taught. This rule keeps it out, not the one of #80 for thinking."""
    pool = [_pooled("claude", 1), _pooled("gemini", 2, effort="off", model="gemini-4-neon-medium"),
            _pooled("old claude log", 3, effort="off")]
    train, val, manifest = fr.assemble(pool, _dense_rules(rules, tool_slices_need_thinking=True, thinking_models=["claude-*"]))
    assert _sessions(train, val) == ["claude"]
    assert (manifest["left_out"]["thinking_not_taught"], manifest["left_out"]["tool_without_thinking"]) == (1, 1)
    train, val, manifest = fr.assemble(pool, _dense_rules(rules, tool_slices_need_thinking=False))
    assert _sessions(train, val) == ["claude", "old claude log"]
    assert (manifest["left_out"]["thinking_not_taught"], manifest["left_out"]["tool_without_thinking"]) == (1, 0)


def test_the_rules_file_teaches_thinking_from_claude_models_only():
    """#86: the developer's rule of 2026-12-26."""
    assert RULES["examples"]["thinking_models"] == ["claude-*"]


def test_a_given_example_with_thinking_of_a_model_outside_thinking_models_is_refused(rules):
    """A given example skips _clean(), so the rule is applied to it here; the pool example with the same prompt is kept."""
    rules["examples"]["thinking_models"] = ["claude-*"]
    gemini, claude = built(think="a long plan", effort="high"), built(think="read it first", effort="high", prompt="another task entirely")
    gemini["metadata"]["model"], claude["metadata"]["model"] = "gemini-4-carbon-enterprise", "claude-opus-5-6"
    merged, counts = fr.merge_examples([built()], [gemini, claude], rules, count)
    assert [e["reasoning_effort"] for e in merged] == ["off", "high"]
    assert (counts["thinking_not_taught"], counts["replaced"], counts["added"]) == (1, 0, 1)


def test_a_given_example_that_only_shows_such_thinking_as_context_is_refused_too(rules):
    """The thinking of a model outside thinking_models is not shown either, whoever the example is labelled as."""
    rules["examples"]["thinking_models"] = ["claude-*"]
    shown = built(think="a long plan", effort="high")
    shown["metadata"]["model"] = "gemini-4-carbon-enterprise"
    for m in shown["messages"]:
        m["train"] = False
    mixed = built(think="a long plan", effort="high", prompt="another task entirely")
    mixed["metadata"]["model"] = "claude-opus-5-6"
    next(m for m in mixed["messages"] if m.get("reasoning_content"))["model"] = "gemini-4-neon-medium"
    merged, counts = fr.merge_examples([], [shown, mixed], rules, count)
    assert (merged, counts["thinking_not_taught"], counts["added"]) == ([], 2, 0)


def test_cjk_in_thinking_that_is_not_taught_does_not_cost_the_answer(rules):
    """The leak is in text that is removed, so the answer is clean language data; in taught thinking it still fails the turn."""
    rules["examples"]["thinking_models"] = ["claude-*"]
    answer = say("A cache keeps answers that were costly to make.", "\u7f13\u5b58 is the word for it")
    [ex] = build(record(user("what is a cache?"), *by("gemini-4-neon-medium", answer), source="antigravity"), rules)
    assert [(m["reasoning_content"], m["train"]) for m in ex["messages"] if m["role"] == "assistant"] == [("", True)]
    assert build(record(user("what is a cache?"), *by("claude-opus-5-6", answer)), rules) == []


# #95, #96, #77, #38, #99: v4 text fixes, blind_edit recovery, multimodal tool images, and Deepseek Harness alignment

def test_image_notice_is_not_taken_as_a_request_anchor(rules):
    """#95: Claude Code's `[Image: original ...]` notice is 107 chars, above min_anchor_chars, and must never start a task."""
    rules["examples"].update(max_tokens=140, min_anchor_chars=40, min_resumed_turns=1)
    notice = "[Image: original 1440x900, displayed at 1152x720. Multiply coordinates by 1.25 to map to original image.]"
    req = "Build the complete architectural portfolio landing page and verify layout in headless browser."
    msgs = [
        user(req),
        {"role": "assistant", "content": "", "reasoning_content": "capture and inspect",
         "tool_calls": [{"id": "c_pic", "type": "function", "function": {"name": "Read", "arguments": '{"file_path": "shot.png"}'}}]},
        {"role": "tool", "tool_call_id": "c_pic", "content": ""},
        user(notice),
        call(1, "looks slightly off", '{"path": "a.py"}'),
        result(1, "line 1"),
        *[m for i in range(2, 10) for m in (call(i, "next check", '{"path": "a.py"}'), result(i, "ok " * 8))],
    ]
    exs = build(record(*msgs), rules)
    assert len(exs) >= 2
    for ex in exs:
        first_u = next(m["content"] for m in ex["messages"] if m["role"] == "user")
        assert not str(first_u).startswith("[Image: original")
        assert req in str(first_u)
    # Without an attached image, the turn immediately after the notice stays blind_picture (train=False)
    for ex in exs:
        for idx, m in enumerate(ex["messages"]):
            if m["role"] == "user" and str(m["content"]).startswith("[Image: original"):
                nxt = next((x for x in ex["messages"][idx + 1:] if x["role"] == "assistant"), None)
                if nxt is not None:
                    assert nxt["train"] is False


def _long_result(middle):
    return "\n".join([*(f"line_{k} = {k}" for k in range(40)), middle, *(f"tail_{k} = {k}" for k in range(40))])


def _runs(command, think="run the failing entry"):
    return {"role": "assistant", "content": "", "reasoning_content": think,
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "Bash", "arguments": json.dumps({"command": command})}}]}


def test_a_line_of_a_cut_result_that_the_next_turn_uses_stays_in_the_example(rules):
    """#96: the teacher read the whole result; cut down to its ends, the turn after it would use a name it never saw."""
    rules["examples"].update(max_tokens=400, max_tool_result_chars=300)
    middle = "target_entry = special_pipeline_module.run_verification_step(4829)"
    msgs = [user("Inspect the runner output and call the failing entry point directly."),
            call(0, "read the runner log", '{"path": "runner.py"}'), result(0, _long_result(middle)),
            _runs("python -c 'import special_pipeline_module; special_pipeline_module.run_verification_step(4829)'"),
            result(1), say("Verified.", "all green")]
    [ex] = build(record(*msgs), rules)
    shown = ex["messages"][2]["content"]
    assert middle in shown and fr.CUT in shown and len(shown) < 400
    assert "cut_words" not in ex["messages"][2]
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True, True]


def test_the_lines_that_the_next_turn_uses_may_take_as_much_room_as_the_ends(rules):
    """#96: with a quarter of the limit for them, 118 turns of a sample were held back; with all of it, 48, for 1.3% more tokens."""
    rules["examples"].update(max_tokens=600, max_tool_result_chars=300)
    names = [f"special_pipeline_module_{k}.run_verification_step_{k}" for k in range(3)]
    msgs = [user("Inspect the runner output and call the failing entry point directly."),
            call(0, "read the runner log", '{"path": "runner.py"}'), result(0, _long_result("\n".join(f"entry = {n}()" for n in names))),
            _runs("python -c '" + "; ".join(f"{n}()" for n in names) + "'"), result(1), say("Verified.", "all green")]
    [ex] = build(record(*msgs), rules)
    assert all(n in ex["messages"][2]["content"] for n in names)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True, True]


def test_a_turn_that_uses_a_word_the_cut_result_cannot_keep_is_not_taught(rules):
    """#96, for what does not fit: the line is longer than the room for kept lines, so the turn stays as context."""
    rules["examples"].update(max_tokens=400, max_tool_result_chars=300)
    middle = "target_entry = special_pipeline_module.run_verification_step(4829)  # " + "padding " * 40
    msgs = [user("Inspect the runner output and call the failing entry point directly."),
            call(0, "read the runner log", '{"path": "runner.py"}'), result(0, _long_result(middle)),
            _runs("python -c 'import special_pipeline_module; special_pipeline_module.run_verification_step(4829)'"),
            result(1), say("Verified.", "all green")]
    out = Counter()
    [ex] = fr.build_examples(record(*msgs), rules, count, outcomes=out)
    assert "special_pipeline_module" not in ex["messages"][2]["content"]
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, False, True]
    assert out[("m", "truncated_context")] == 1
    # A turn that uses nothing of the removed part is taught as before
    msgs[3] = _runs("python runner.py --verbose", "run it again")
    [ex] = build(record(*msgs), rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True, True]
    # An ordinary long word is no name that the turn must have read: 3 of 76 sampled turns were held back for one
    msgs[2] = result(0, _long_result("everything synchronously  # " + "padding " * 40))
    msgs[3] = _runs("python runner.py --verbose", "run everything synchronously this time")
    [ex] = build(record(*msgs), rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True, True]


def test_the_results_that_a_resumed_turn_answers_are_not_cleared(rules):
    """#96: `keep_results` counted results, not turns, so after a turn with more parallel calls the first results were cleared.

    All 7 taught turns of v3.1 that came right after a cleared result were of this kind (4 to 14 parallel calls).
    """
    rules["examples"].update(max_tokens=280, keep_results=2, min_resumed_turns=1)
    reads = {"role": "assistant", "content": "", "reasoning_content": "read four files",
             "tool_calls": [{"id": f"cp{k}", "type": "function", "function": {"name": "Read", "arguments": json.dumps({"file_path": f"f{k}.txt"})}}
                            for k in range(4)]}
    answers = [{"role": "tool", "tool_call_id": f"cp{k}", "content": f"port_{k}"} for k in range(4)]
    steps = [m for i in range(2) for m in (call(i, "look", json.dumps({"path": f"log{i}.txt"})), result(i, "pad " * 80))]
    exs = build(record(user("Check all four config files and summarize."), *steps, reads, *answers, say("All four configs match.", "summarize")), rules)
    resumed = exs[-1]["messages"]
    assert resumed[-1]["content"] == "All four configs match." and resumed[-1]["train"]
    assert fr.CLEARED in [m["content"] for m in resumed]  # an older result was cleared, so this is a resumed example
    assert [m["content"] for m in resumed if m["role"] == "tool" and m["tool_call_id"].startswith("cp")] == [f"port_{k}" for k in range(4)]


def test_a_session_of_a_disabled_source_gives_no_example_and_a_turn_of_a_denied_model_is_not_taught(rules):
    """#77: 02 drops both, but an export written before the source was disabled, or on another machine, still holds them."""
    rules["examples"]["max_tokens"] = 200
    rules["sources"]["codex"]["enabled"] = False
    out = Counter()
    session = record(user("Fix the bug in the app"), call(0, "check"), result(0), say("done", "ok"), source="codex")
    assert fr.build_examples(session, rules, count, outcomes=out) == []
    assert out == {("m", "source_disabled"): 2}

    assert "gpt-*" in rules["global_model_denylist"]
    mixed = record(user("Fix the bug in the app"), {**call(0, "check"), "model": "gpt-5.4-codex"}, result(0), say("done", "ok"))
    out = Counter()
    [ex] = fr.build_examples(mixed, rules, count, outcomes=out)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True]
    assert out == {("gpt-5.4-codex", "model_denied"): 1, ("m", "taught"): 1}


def test_a_harness_denial_a_harness_fault_a_failed_patch_and_a_powershell_error_record_are_failures():
    """#38: none of these starts with `Error:`, and PowerShell exits 0 after an error record."""
    for failure in (
        "Permission for this action was denied by the Claude Code auto mode classifier. Reason: [Unauthorized Access].",
        "INVALID_ARGS: keepVisible expected boolean",
        "Internal Error ()",
        "apply_patch verification failed: Failed to find expected lines",
        "Copy-Item : Cannot find path 'C:\\work\\a.txt' because it does not exist.\nAt line:1 char:1\n"
        "    + CategoryInfo          : ObjectNotFound: (C:\\work\\a.txt:String) [Copy-Item], ItemNotFoundException\n"
        "    + FullyQualifiedErrorId : PathNotFound,Microsoft.PowerShell.Commands.CopyItemCommand",
    ):
        assert fr._is_error(result(1, failure)), failure
    for fine in (
        "src/errors.py\nsrc/internal_error_page.html\ndocs/permission-denied.md",  # a file listing
        "1\tif (!ok) throw new Error('the codec is not supported: invalid arguments');",  # a file that was read
        # what PowerShell makes of a progress line that a program wrote to stderr
        "build : > build - step 3 of 9\n    + CategoryInfo          : NotSpecified: (> build:String) [], RemoteException\n"
        "    + FullyQualifiedErrorId : NativeCommandError\n\nbuilt in 4s",
    ):
        assert not fr._is_error(result(1, fine)), fine


def test_an_old_write_that_is_shortened_keeps_the_lines_a_later_edit_quotes(rules):
    """#99: 60 of the 83 untaught `Edit` turns of v3.1 quoted a file whose `Write` the task so far showed without its middle."""
    rules["examples"].update(max_tokens=390, max_old_argument_chars=120, keep_results=2, min_resumed_turns=1)
    code = "\n".join([*(f"const line_{k} = {k};" for k in range(30)), "const heroColor = '#112233';", *(f"const end_{k} = {k};" for k in range(30))])
    write = {"role": "assistant", "content": "", "reasoning_content": "write the scene",
             "tool_calls": [{"id": "cw", "type": "function", "function": {"name": "Write", "arguments": json.dumps({"file_path": "scene.ts", "content": code})}}]}
    edit = {"role": "assistant", "content": "", "reasoning_content": "change the hero color",
            "tool_calls": [{"id": "ce", "type": "function", "function": {"name": "Edit", "arguments": json.dumps(
                {"file_path": "scene.ts", "old_string": "const heroColor = '#112233';", "new_string": "const heroColor = '#ffaa00';"})}}]}
    checks = [m for i in range(1, 4) for m in (call(i, f"check {i}", json.dumps({"path": f"out{i}.log"})), result(i, "ok " * 20))]
    msgs = [user("Create scene.ts, run the checks, and tune the hero color."), write, {"role": "tool", "tool_call_id": "cw", "content": "written"},
            *checks, edit, {"role": "tool", "tool_call_id": "ce", "content": "edited"}, say("Updated the hero color.", "done")]
    resumed = build(record(*msgs), rules)[-1]["messages"]
    [written] = [c["function"]["arguments"]["content"] for m in resumed for c in m.get("tool_calls") or [] if c["function"]["name"] == "Write"]
    assert "const heroColor = '#112233';" in written and fr.CUT in written and len(written) < len(code) // 3
    assert [m["train"] for m in resumed if any(c["function"]["name"] == "Edit" for c in m.get("tool_calls") or [])] == [True]


def test_a_very_long_plan_before_a_small_step_is_not_taught(rules):
    """#99: 43 taught turns of v3.1 think for over 20,000 characters and then act in under 2,000; base Qwen4 does that already."""
    rules["examples"].update(max_tokens=5000, bloated_plan_think_chars=500, bloated_plan_max_action_chars=100)
    plan = "Plan every coordinate in detail. " * 20
    out = Counter()
    msgs = [user("Fix the layout and verify that the tests pass."), call(0, plan), result(0, "def f(): pass"),
            say("Fixed and verified.", "it is clean")]
    [ex] = fr.build_examples(record(*msgs), rules, count, outcomes=out)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, True]
    assert out[("m", "bloated_plan")] == 1
    # As long a plan before a large step is what a hard task takes, and stays taught
    msgs[1] = call(0, plan, json.dumps({"path": "a.py", "content": "x = 1\n" * 40}))
    [ex] = build(record(*msgs), rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [True, True]


def test_the_opening_example_of_a_session_is_among_those_the_session_keeps(rules):
    """#99: the first steps of a task (load the skill, read, plan) teach little for their size, and the limit left them out in 12 sessions."""
    opening, *rest = [_pooled("long", i, tokens=tokens) for i, tokens in enumerate([400, 100, 300, 200])]
    opening["metadata"]["opening"] = True
    kept, left = fr._worth_their_size([opening, *rest], _dense_rules(rules, max_examples_per_session=2)["examples"])
    assert sorted(e["metadata"]["tokens"] for e in kept) == [100, 400] and left["over_session_limit"] == 2


def _pooled_call(session, name, arguments, tokens=1000):
    e = _pooled(session, 0, tokens=tokens)
    e["messages"][1]["tool_calls"][0]["function"].update(name=name, arguments=arguments)
    return e


def test_a_script_written_into_a_shell_call_does_not_put_its_example_before_others(rules):
    """#99: 4,310 taught Bash calls of v3.1 are over 1,500 characters; a 30,000-character heredoc made its example the one a session kept."""
    script = _pooled_call("long", "Bash", {"command": "cat <<'EOF' > x.js\n" + "x = 1;\n" * 900 + "EOF"})
    written = _pooled_call("long", "Write", {"file_path": "app.js", "content": "init();\n" * 300})
    cfg = _dense_rules(rules, max_examples_per_session=1, max_density_call_chars=1500, min_taught_chars_per_token=0.3)["examples"]
    kept, left = fr._worth_their_size([script, written], cfg)
    assert kept == [written] and left["over_session_limit"] == 1
    # The limit is for the order within a session only: alone, the example still teaches enough for its size
    assert fr._worth_their_size([_pooled_call("other", "Bash", {"command": "x = 1;\n" * 900}, tokens=6000)], cfg)[0]
    cfg["max_density_call_chars"] = None
    assert fr._worth_their_size([script, written], cfg)[0] == [script]


IMAGE_NOTICE = "[Image: original 1600x900, displayed at 1024x576. Multiply coordinates by 1.56 to map to original image.]"


def _screenshot(k, picture=True):
    """A turn that reads a screenshot, the result (with the picture that 02 extracted, or without), the harness's notice, and the turn after."""
    look = {"role": "assistant", "content": "", "reasoning_content": f"open shot {k}",
            "tool_calls": [{"id": f"ci{k}", "type": "function", "function": {"name": "Read", "arguments": json.dumps({"file_path": f"shot{k}.png"})}}]}
    seen = {"role": "tool", "tool_call_id": f"ci{k}", "content": ""} | ({"images": [{"path": f"hash{k}.jpg", "width": 1024, "height": 576}]} if picture else {})
    fix = {"role": "assistant", "content": "", "reasoning_content": f"critique shot {k} and adjust the spacing",
           "tool_calls": [{"id": f"cb{k}", "type": "function", "function": {"name": "Bash", "arguments": json.dumps({"command": f"echo fix {k}"})}}]}
    return [look, seen, user(IMAGE_NOTICE), fix, {"role": "tool", "tool_call_id": f"cb{k}", "content": "ok"}]


def _critiques(examples):
    return {m["reasoning_content"]: m["train"] for e in examples for m in e["messages"] if m["role"] == "assistant" and m.get("train")
            and m["reasoning_content"].startswith("critique")}


def test_the_turn_after_a_picture_is_taught_when_the_example_holds_the_picture(rules):
    """#99: 02 drops the pictures, so v3.1 teaches none of the 1,173 turns that look at one (`blind_picture`)."""
    rules["examples"].update(max_tokens=5000, keep_images=3)
    msgs = [user("Create the landing page and inspect the screenshots."), *_screenshot(0), *_screenshot(1, picture=False), say("Looks fine now.", "done")]
    out = Counter()
    [ex] = fr.build_examples(record(*msgs), rules, count, outcomes=out)
    assert [m.get("images") for m in ex["messages"] if m["role"] == "tool"] == [[{"path": "hash0.jpg", "width": 1024, "height": 576}], None, None, None]
    # The notice goes where the picture is there, and stays where it stands for a picture that the example cannot show
    assert [m["content"] for m in ex["messages"] if m["role"] == "user"][1:] == [IMAGE_NOTICE]
    assert _critiques([ex]) == {"critique shot 0 and adjust the spacing": True}
    assert out[("m", "blind_picture")] == 1
    # One token per 32x32 pixels and two around the picture
    assert ex["metadata"]["tokens"] == count(ex["messages"]) + 32 * 18 + 2
    # Without the rule, a session is text only as before
    rules["examples"]["keep_images"] = 0
    [ex] = build(record(*msgs), rules)
    assert not any("images" in m for m in ex["messages"]) and _critiques([ex]) == {}


def test_a_small_picture_costs_the_tokens_that_the_processor_enlarges_it_to(rules):
    """A picture under 65,536 pixels is enlarged before it is cut into patches: 96 x 80 becomes 72 tokens, not 3 x 3 (#100)."""
    rules["examples"].update(max_tokens=5000, keep_images=3)
    shot = _screenshot(0)
    shot[1]["images"] = [{"path": "icon.jpg", "width": 96, "height": 80}]
    [ex] = fr.build_examples(record(user("Create the icon and inspect it."), *shot, say("Looks fine now.", "done")), rules, count)
    assert ex["metadata"]["tokens"] == count(ex["messages"]) + 72 + 2


def test_the_pictures_that_a_resumed_turn_answers_are_all_kept(rules):
    """A turn often reads several screenshots at once: 152 turns that answer up to three pictures were held back by a later one."""
    rules["examples"].update(max_tokens=5000, keep_images=2, min_resumed_turns=1)
    look = {"role": "assistant", "content": "", "reasoning_content": "open both shots",
            "tool_calls": [{"id": f"cp{k}", "type": "function", "function": {"name": "Read", "arguments": json.dumps({"file_path": f"pair{k}.png"})}}
                           for k in range(2)]}
    seen = [{"role": "tool", "tool_call_id": f"cp{k}", "content": "", "images": [{"path": f"pair{k}.jpg", "width": 1024, "height": 576}]} for k in range(2)]
    both = {"role": "assistant", "content": "", "reasoning_content": "critique both shots side by side",
            "tool_calls": [{"id": "cf", "type": "function", "function": {"name": "Bash", "arguments": json.dumps({"command": "echo fix both"})}}]}
    msgs = [user("Create the landing page and inspect the screenshots."), *_screenshot(0), look, *seen, both,
            {"role": "tool", "tool_call_id": "cf", "content": "ok"}, *_screenshot(3), say("Looks fine now.", "done")]
    exs = build(record(*msgs), rules)
    assert _critiques(exs) == {"critique shot 0 and adjust the spacing": True, "critique both shots side by side": True,
                               "critique shot 3 and adjust the spacing": True}
    assert all(sum(len(m.get("images") or ()) for m in e["messages"]) <= 2 for e in exs)


def test_a_result_with_more_pictures_than_an_example_keeps_shows_its_latest(rules):
    """One call can return several screenshots; the turn after it still sees the last ones."""
    rules["examples"].update(max_tokens=5000, keep_images=2)
    shot = _screenshot(0)
    shot[1]["images"] = [{"path": f"hash{k}.jpg", "width": 1024, "height": 576} for k in range(3)]
    [ex] = build(record(user("Create the landing page and inspect the screenshots."), *shot, say("Looks fine now.", "done")), rules)
    [seen] = [m for m in ex["messages"] if m["role"] == "tool" and m.get("images")]
    assert [p["path"] for p in seen["images"]] == ["hash1.jpg", "hash2.jpg"] and fr.PICTURE_CLEARED in seen["content"]
    assert _critiques([ex]) == {"critique shot 0 and adjust the spacing": True}
    assert ex["metadata"]["tokens"] == count(ex["messages"]) + 2 * (32 * 18 + 2)


def test_an_example_keeps_only_its_latest_pictures_and_a_further_one_teaches_the_rest(rules):
    """#99: a session shows up to 42 pictures, about 580 tokens each at 1024 pixels; every turn that looks at one is still taught once."""
    rules["examples"].update(max_tokens=5000, keep_images=2, min_resumed_turns=1)
    msgs = [user("Create the landing page and inspect the screenshots."), *(m for k in range(5) for m in _screenshot(k)), say("Looks fine now.", "done")]
    exs = build(record(*msgs), rules)
    assert len(exs) > 1
    assert all(sum(len(m.get("images") or ()) for m in e["messages"]) <= 2 for e in exs)
    assert _critiques(exs) == {f"critique shot {k} and adjust the spacing": True for k in range(5)}
    # No turn is taught right after a picture that its example no longer holds
    for e in exs:
        for before, m in zip(e["messages"], e["messages"][1:]):
            assert not (m.get("train") and before["role"] == "tool" and fr.PICTURE_CLEARED in before["content"])
    assert not any(m["content"] == IMAGE_NOTICE for e in exs for m in e["messages"])


def _efforts(rules, model, *thoughts):
    msgs = [user("Design the storage layout and write the interfaces, then verify them."),
            *(m for k, t in enumerate(thoughts) for m in (call(k, t, json.dumps({"path": f"f{k}.py"})), result(k, "ok"))), say("Ready.", "done")]
    return [e["reasoning_effort"] for e in build(record(*by(model, *msgs)), rules)]


def test_an_example_is_given_the_effort_that_its_longest_taught_thought_shows(rules):
    """#99: the template has four efforts and v3.1 teaches two; 205 of its 596 thinking examples hold a thought over 4,000 characters."""
    rules["examples"].update(max_tokens=5000, effort_gears={"low_below": 250, "xhigh_above": 4000, "xhigh_models": ["claude-opus-5-6"]})
    deep = "Weigh the trade-offs across the modules. " * 100
    assert _efforts(rules, "claude-opus-5-6", "read it first", deep) == ["xhigh"]
    assert _efforts(rules, "claude-opus-5-6", "read it first", "then write it") == ["low"]
    assert _efforts(rules, "claude-opus-5-6", "read it first", "Compare the two layouts before writing. " * 10) == ["high"]
    # A long thought of a model that is not named is a summary or a translation, not deep planning
    assert _efforts(rules, "claude-opus-5-5", "read it first", deep) == ["high"]
    rules["examples"]["effort_gears"] = None
    assert _efforts(rules, "claude-opus-5-6", "read it first", deep) == ["high"]


# --- v5 efficiency policy (2026-12-28 Qwen4-35B-A3B behavior audit) ---

def test_v5_readonly_budget_applies_with_visible_text_and_protected_teacher(rules):
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    rules["examples"]["efficiency"] = {"readonly_think_chars": 1500, "rewritten_only_models": ["claude-opus-5-6"]}
    long_think = " ".join(
        f"Tracing module_{i} dependency graph and checking invariant_{i} across callers." for i in range(40))
    assert len(long_think) > 1500
    read = named(1, "Read", file_path="app.py", think=long_think) | {
        "content": "Let me inspect app.py.", "v5_source": "stage2_qwen4_batch"}
    final = say("done", "The check passed.") | {"v5_source": "stage2_qwen4_batch"}
    rec = record(user("inspect and update app.py"), read, result(1), final, source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"  # protected teacher; the efficiency rule still applies
    [ex] = build(rec, rules)
    flags = [m["train"] for m in ex["messages"] if m["role"] == "assistant"]
    assert flags == [False, True]
    # Controlled: the same turn with a short thought is taught.
    short_read = read | {"reasoning_content": "Read app.py to check the current implementation."}
    rec2 = record(user("inspect and update app.py"), short_read, result(1), final, source="claude")
    rec2["metadata"]["model"] = "claude-opus-5-6"
    [ex2] = build(rec2, rules)
    assert [m["train"] for m in ex2["messages"] if m["role"] == "assistant"] == [True, True]


def test_v5_rewritten_only_models_teach_only_marked_rewrites(rules):
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    rules["examples"]["efficiency"] = {"rewritten_only_models": ["claude-opus-5-6", "claude-fable-5-2"]}
    msgs = [
        user("fix the broken test"),
        named(1, "Read", file_path="a.py", think="I'm reading the file to find the assert."),
        result(1),
        named(2, "Edit", file_path="a.py", old_string="x", new_string="y",
              think="The assertion expects y, so replace x with y.") | {"v5_source": "stage2_qwen4_batch"},
        result(2),
        say("fixed", "The test passes now.") | {"v5_source": "stage2_qwen4_batch"},
    ]
    rec = record(*msgs, source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"
    [ex] = build(rec, rules)
    assert [(m["reasoning_content"], m["train"]) for m in ex["messages"] if m["role"] == "assistant"] == [
        ("I'm reading the file to find the assert.", False),
        ("The assertion expects y, so replace x with y.", True),
        ("The test passes now.", True),
    ]


def test_v5_a_summary_only_window_is_dropped_not_taught_as_off(rules):
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    rules["examples"]["efficiency"] = {"rewritten_only_models": ["claude-opus-5-6"]}
    msgs = [user("fix the broken test"),
            named(1, "Read", file_path="a.py", think="I'm reading the file to find the assert."), result(1),
            say("fixed", "The test passes now.")]
    rec = record(*msgs, source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"
    assert build(rec, rules) == []


def test_v5_empty_thinking_context_is_not_built_in_thinking_mode(rules):
    rules["examples"].update(max_tokens=200)
    rules["examples"]["efficiency"] = {"forbid_empty_thinking": True}
    assert build(record(user(), call(0, think=""), result(0), say("it passed", "it passed")), rules) == []


def test_v5_empty_thinking_context_can_be_filled_for_non_taught_turns(rules):
    rules["examples"].update(max_tokens=200)
    rules["examples"]["efficiency"] = {"empty_thinking_context": "fill"}
    [ex] = build(record(user(), call(0, think=""), result(0), say("it passed", "it passed")), rules)
    first, last = [m for m in ex["messages"] if m["role"] == "assistant"]
    assert first["train"] is False
    assert first["reasoning_content"] == "Next I will call the read tool."
    assert "_context_fill" not in first
    assert last["train"] is True and last["reasoning_content"] == "it passed"


def test_v5_short_thoughts_stay_high_when_low_gear_is_disabled(rules):
    rules["examples"].update(max_tokens=5000,
                             effort_gears={"low_below": 0, "xhigh_above": 4000, "xhigh_models": ["claude-opus-5-6"]})
    assert _efforts(rules, "claude-opus-5-6", "read it first", "then write it") == ["high"]


def test_boolean_tool_args_coerce_string_booleans_and_infer_boolean_schema(rules):
    """#110: stringified booleans like run_in_background='true' must become JSON booleans in both calls and schema."""
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    agent = named(1, "Agent", prompt="scan tests", run_in_background="true", think="Run the scan in background.")
    edit = named(2, "Edit", file_path="app.py", old_string="a", new_string="b", replace_all="false",
                 think="Replace the first match in app.py.")
    rec = record(user("check and fix app.py"), agent, result(1, "app.py has a"), edit, result(2, "ok"),
                 say("done", "The edit succeeded."), source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"
    [ex] = build(rec, rules)
    calls = [c["function"] for m in ex["messages"] if m["role"] == "assistant" for c in (m.get("tool_calls") or [])]
    assert calls[0]["arguments"]["run_in_background"] is True
    assert calls[1]["arguments"]["replace_all"] is False
    schemas = {t["function"]["name"]: t["function"]["parameters"]["properties"] for t in ex["tools"]}
    assert schemas["Agent"]["run_in_background"] == {"type": "boolean"}
    assert schemas["Edit"]["replace_all"] == {"type": "boolean"}


def test_v5_unteach_bash_file_writes_masks_heredoc_and_python_patch_but_keeps_tests(rules):
    """#110: under v5 efficiency policy, shell file-write hacks stay context-only while test commands stay taught."""
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    rules["examples"]["efficiency"] = {"unteach_bash_file_writes": True}
    hack = named(1, "Bash", command="cat > app.py <<'EOF'\nprint(1)\nEOF", think="Write app.py via heredoc.")
    py_patch = named(2, "Bash", command="python - <<'EOF'\np='app.py'; s=open(p).read().replace('1','2'); open(p,'w').write(s)\nEOF",
                     think="Patch app.py via inline python.")
    test_run = named(3, "Bash", command="pytest tests/ -q", think="Run pytest to verify.")
    rec = record(user("update app.py and verify"), hack, result(1), py_patch, result(2), test_run, result(3, "1 passed"),
                 say("done", "Tests pass."), source="claude")
    rec["metadata"]["model"] = "claude-opus-5-6"
    [ex] = build(rec, rules)
    assert [m["train"] for m in ex["messages"] if m["role"] == "assistant"] == [False, False, True, True]

    # Without the v5 flag, default behavior stays unchanged.
    rules["examples"]["efficiency"] = {}
    [ex_default] = build(rec, rules)
    assert [m["train"] for m in ex_default["messages"] if m["role"] == "assistant"] == [True, True, True, True]


def test_v5_rewritten_validation_seed_holds_out_rewritten_sessions_without_moving_unrewritten_split(rules):
    """#110: rewritten sessions extracted strictly from v4 train have hash >= validation_share under seed=3407;
    rewritten_validation_seed splits them into val without disturbing the unrewritten off-mode split."""
    import hashlib
    base_seed = 3407
    val_share = 0.2
    rules["examples"].update(
        target_tokens=50000, slice_shares={"planning": 0.8, "language": 0.2}, max_off_share=0.5,
        max_session_share=1.0, max_overlap=1.0, validation_share=val_share, seed=base_seed,
        rewritten_validation_seed=20261228, min_taught_chars_per_token=0, max_examples_per_prompt=100,
    )
    # Build 20 rewritten sessions guaranteed to have hash >= 0.2 under base_seed (simulating train_only extraction)
    rules_base = json.loads(json.dumps(rules))
    rules_base["examples"].pop("rewritten_validation_seed", None)
    off_pool = [
        {
            "messages": [user(f"ask {j:03d}"), {**say(f"ans {j:03d}", ""), "train": True}],
            "tools": [], "reasoning_effort": "off",
            "metadata": {"source": "gemini_enterprise", "model": "gemini-4-neon-enterprise", "session": f"off_{j:03d}", "slice": "language", "tokens": 20, "weight": 1.0},
        }
        for j in range(20)
    ]

    rw_pool = []
    i = 0
    while len(rw_pool) < 20:
        sid = f"rw_{i:03d}"
        i += 1
        cand = {
            "messages": [user(f"task {sid}"), {**say(f"reply {sid}", f"reason {sid}"), "train": True, "v5_source": "stage2_qwen4_batch"}],
            "tools": [{"type": "function", "function": {"name": "Edit", "parameters": {"type": "object", "properties": {}}}}],
            "reasoning_effort": "high",
            "metadata": {"source": "claude", "model": "claude-opus-5-6", "session": sid, "slice": "planning", "tokens": 50, "weight": 1.0},
        }
        _, check_val, _ = fr.assemble([cand], rules_base)
        if check_val:
            continue
        rw_pool.append(cand)

    # Without rewritten_validation_seed, 0 rewritten sessions land in val
    _, no_seed_val, _ = fr.assemble(rw_pool + off_pool, rules_base)
    assert [e for e in no_seed_val if e["reasoning_effort"] == "high"] == []
    off_val_want = {e["metadata"]["session"] for e in no_seed_val if e["reasoning_effort"] == "off"}

    # With rewritten_validation_seed, rewritten sessions split into val while off examples stay identical to base_seed
    train, val, _ = fr.assemble(rw_pool + off_pool, rules)
    val_rw = [e for e in val if e["reasoning_effort"] == "high"]
    train_rw = [e for e in train if e["reasoning_effort"] == "high"]
    assert len(val_rw) >= 1 and len(train_rw) >= 1
    off_val_got = {e["metadata"]["session"] for e in val if e["reasoning_effort"] == "off"}
    assert off_val_got == off_val_want and len(off_val_got) >= 1


# --- v5.2 pipeline fixes (2026-12-29) ---

def test_v5_2_session_id_distinguishes_same_opener_and_matches_extractor(rules):
    """Sessions sharing a harness caveat opener must not collapse into one session; 03 and the extractor agree."""
    from scripts.v5_distill.extractor import compute_session_id
    rules["examples"].update(max_tokens=5000)
    opener = "<local-command-caveat>The command below was run directly in Claude Code, not sent to you as a request, and its output goes straight to the user. It is recorded here as context for later messages.</local-command-caveat>"
    first = record(user(opener), user("please fix the broken test"), call(1), result(1), say("first", "the first task passed"))
    second = record(user(opener), user("now please fix the other test"), call(2), result(2), say("second", "the second task passed"))
    ex1 = build(first, rules)
    ex2 = build(second, rules)
    assert ex1 and ex2
    assert ex1[0]["metadata"]["session"] != ex2[0]["metadata"]["session"]
    assert ex1[0]["metadata"]["session"] == compute_session_id(first["messages"])
    assert ex2[0]["metadata"]["session"] == compute_session_id(second["messages"])
    assert build(first, rules)[0]["metadata"]["session"] == ex1[0]["metadata"]["session"]


def test_v5_2_mega_examples_per_session_map_overrides_the_default_cap(rules):
    pool = [_pooled("mega", i, tokens=100) for i in range(3)] + [_pooled("normal", 9, tokens=100)]
    cfg = rules["examples"]
    cfg.update(min_taught_chars_per_token=0, max_examples_per_session=10,
               mega_examples_per_session={"mega": 1}, tool_slices_need_thinking=False, thinking_models=None)
    kept, left = fr._worth_their_size(pool, cfg)
    assert sum(e["metadata"]["session"] == "mega" for e in kept) == 1
    assert sum(e["metadata"]["session"] == "normal" for e in kept) == 1
    assert left["over_session_limit"] == 2


def test_v5_2_parallel_reads_are_exempt_from_the_readonly_think_budget(rules):
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    rules["examples"]["efficiency"] = {"readonly_think_chars": 1500}
    long_think = " ".join(
        f"Tracing module_{i} dependency graph and checking invariant_{i} across callers." for i in range(40))
    assert len(long_think) > 1500
    pair = {"role": "assistant", "content": "", "reasoning_content": long_think, "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "Read", "arguments": {"file_path": "a.py"}}},
        {"id": "c2", "type": "function", "function": {"name": "Read", "arguments": {"file_path": "b.py"}}},
    ]}
    rec = record(user("inspect a.py and b.py, then report what is broken"),
                 pair, {"role": "tool", "tool_call_id": "c1", "content": "def a(): pass"},
                 {"role": "tool", "tool_call_id": "c2", "content": "def b(): pass"},
                 say("done", "The check passed."))
    [ex] = build(rec, rules)
    flags = [m["train"] for m in ex["messages"] if m["role"] == "assistant"]
    assert flags == [True, True]


def test_v5_2_zero_think_rewritten_only_model_is_eligible_for_backfill_path(rules):
    """A zero-think Opus 5.6 turn has no narrator summary to protect; it must be eligible (off here) not dropped."""
    rules["examples"].update(max_tokens=5000, thinking_models=["claude-*"])
    rules["examples"]["efficiency"] = {"rewritten_only_models": ["claude-opus-5-6"]}
    rec = record(user("fix the broken test"), named(1, "Read", file_path="a.py", think=""), result(1),
                 say("The test passes now.", ""))
    rec["metadata"]["model"] = "claude-opus-5-6"
    exs = build(rec, rules)
    assert exs
    assert exs[0]["reasoning_effort"] == "off"
    assert all(m.get("train") for m in exs[0]["messages"] if m["role"] == "assistant")


@pytest.mark.parametrize("command", [
    "cmake --build build",
    "ninja -C build",
    "nvcc -c kernel.cu",
    "npx biome check src",
    "npx biome lint src",
    "npx eslint src",
    "npx prettier --check src",
    "npx mypy src",
    "npx pyright",
    "npx jest",
    "node --test",
    "node --check app.js",
    "bash -n script.sh",
    "shellcheck script.sh",
])
def test_v5_2_extended_verify_commands_are_checks(command):
    assert fr._is_check({"name": "Bash", "arguments": {"command": command}})


def test_v5_2_benchmark_sessions_are_excluded_by_config_flag(rules):
    rules["examples"].update(max_tokens=5000, exclude_benchmark=True)
    rec = record(
        user("In `<REPO>/Fable 5.2\\Benchmark\\f05 - Cron Parser`, implement the parser."),
        call(1), result(1), say("It works.", "I checked the parser."),
    )
    assert build(rec, rules) == []
    rules["examples"]["exclude_benchmark"] = False
    assert build(rec, rules)


def test_v5_2_guessed_path_exempts_temporary_scratch_and_task_output(rules):
    rules["examples"]["max_tokens"] = 5000
    for path in ("/tmp/probe.py", "C:/Users/x/AppData/Local/Temp/claude/s/1/scratchpad/notes.md", "tasks/probe.output"):
        rec = record(
            user("Inspect the temporary file and report what it contains"),
            named(1, "Read", think="I will read the temporary file before reporting.", file_path=path),
            result(1, "contents"),
            say("The temporary file contains the expected result.", "I checked the result."),
        )
        assert outcomes_of(rec, rules).get(("m", "guessed_path"), 0) == 0, path
        ex = build(rec, rules)
        assert ex and any(m.get("train") for m in ex[0]["messages"] if m.get("tool_calls")), path


def test_v5_2_mixed_harness_call_is_stripped_without_failing_teachable_turn(rules):
    rules["examples"]["max_tokens"] = 5000
    mixed = {
        "role": "assistant", "content": "",
        "reasoning_content": "I will run the test and then inspect the browser state.",
        "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "Bash", "arguments": {"command": "pytest -q"}}},
            {"id": "c2", "type": "function", "function": {"name": "mcp__browser__execute", "arguments": {"code": "1"}}},
        ],
    }
    rec = record(
        user("Run the tests and report the result"),
        mixed,
        result(1, "1 passed"),
        result(2, "ok"),
        say("The test passed and the browser check was not needed.", "I verified the test result."),
    )
    [ex] = build(rec, rules)
    first = next(m for m in ex["messages"] if m.get("tool_calls"))
    assert [c["function"]["name"] for c in first["tool_calls"]] == ["Bash"]
    assert first.get("train") is True and not first.get("failed")
    assert "mcp__browser__" not in json.dumps(ex)
    assert any(m.get("role") == "tool" and m.get("tool_call_id") == "c1" for m in ex["messages"])


def test_v5_2_template_tag_inside_tool_arguments_is_escaped_without_failing_turn(rules):
    rules["examples"]["max_tokens"] = 5000
    tag = "<" + "think" + ">"
    escaped = "<" + "think" + " >"
    rec = record(
        user("Write note.txt with the literal marker shown in the request"),
        named(1, "Write", think="I will write the note after checking the requested marker.",
              file_path="note.txt", content=f"literal {tag} marker"),
        result(1, "wrote note.txt"),
        say("The note is written with the marker.", "I checked the file write result."),
    )
    [ex] = build(rec, rules)
    first = next(m for m in ex["messages"] if m.get("tool_calls"))
    assert first.get("train") is True and not first.get("failed")
    dumped = json.dumps(ex)
    assert escaped in dumped and tag not in dumped
    assert not any("failed" in m for m in ex["messages"])


def test_v5_2_manifest_reports_build_metrics(rules):
    def long_example(session: str, i: int, *, opening: bool = False, images: bool = False):
        e = _pooled(session, i, tokens=100)
        e["messages"][1]["reasoning_content"] = "checking the file and confirming the result " * 90
        if opening:
            e["metadata"]["opening"] = True
        if images:
            e["messages"][1]["images"] = [{"path": "shot.png"}]
        return e

    cfg = _dense_rules(
        rules, target_tokens=100000, slice_shares={"tool": 1.0}, max_off_share=0.9, max_overlap=1.0,
        validation_share=0.0, max_single_step_share=1.0, max_examples_per_prompt=None,
        max_examples_per_session=10, mega_examples_per_session={"mega": 1},
        min_taught_chars_per_token=10.0, tool_slices_need_thinking=False, thinking_models=None,
    )
    pool = [
        long_example("mega", 1, images=True),
        long_example("mega", 2),
        long_example("mega", 3),
        _pooled("thin", 9, tokens=100),
        long_example("same", 4, opening=True),
        long_example("same", 5, opening=True),
    ]
    train, val, manifest = fr.assemble(pool, cfg)
    metrics = manifest["metrics"]
    assert metrics["mega_cap_hits"] == 2
    assert metrics["density_drops"] == 1
    assert metrics["session_key_collisions"] == 1
    assert metrics["images_kept"] == 1


def test_v5_2_final_emit_never_allows_example_over_max_tokens(rules, monkeypatch):
    rules["examples"]["max_tokens"] = 200
    rec = record(user("please fix the broken test in parser.py"), call(1), result(1), say("done", "checked"))
    orig = fr._with_known_results
    calls = {"n": 0}

    def inflate(messages):
        calls["n"] += 1
        out = list(orig(messages))
        if calls["n"] >= 2:
            out = out + [{"role": "user", "content": "extra " * 600}]
        return out

    monkeypatch.setattr(fr, "_with_known_results", inflate)
    outcomes = Counter()
    examples = fr.build_examples(rec, rules, count, outcomes=outcomes)
    assert examples == []
    assert outcomes[("m", "over_token_limit")] >= 1
