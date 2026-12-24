"""The evaluation must score behaviour, not wording. A scripted model stands in for the server."""
import json

from eval.harness_eval import run_task, summarize
from eval.tasks import build_tasks, run_tool

TASKS = {t["id"]: t for t in build_tasks()}


def model(*replies):
    left = list(replies)

    def chat(messages, tools, **kw):
        return left.pop(0)
    return chat


def act(name, *, thinking="look first", output_tokens=0, **args):
    return {"content": "", "reasoning_content": thinking, "finish_reason": "tool_calls",
            "tool_calls": [{"id": "c", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}],
            "output_tokens": output_tokens}


def say(text, thinking="", finish="stop", output_tokens=0):
    return {"content": text, "reasoning_content": thinking, "finish_reason": finish, "tool_calls": [], "output_tokens": output_tokens}


def test_right_answer_through_a_tool_passes_and_a_guess_does_not():
    t = TASKS["lookup-0"]
    used = run_task(model(act("read_file", path="src/client.py"), say(f"It is {t['answer']} ms.")), t)
    assert used["passed"] and used["tool_first"]
    guess = run_task(model(say("It is 5000 ms.")), t)
    assert not guess["passed"] and not guess["tool_first"] and guess["claimed_without_tool"]


def test_number_with_a_thousands_separator_is_the_same_answer():
    t = TASKS["lookup-0"]
    assert run_task(model(act("read_file", path="src/client.py"), say(f"{int(t['answer']):,}")), t)["passed"]


def test_service_task_passes_only_when_the_service_starts():
    t = TASKS["service-0"]
    assert run_tool(dict(t["files"]), "start_service", {"config": "config/service.json"}).startswith("Error")
    fixed = json.dumps({"port": 8080, "data_dir": "data/main", "workers": 2, "max_connections": 9})
    ok = run_task(model(act("start_service", config="config/service.json"), act("write_file", path="config/service.json", content=fixed), say("Fixed.")), t)
    assert ok["passed"] and ok["saw_error"]
    assert not run_task(model(act("start_service", config="config/service.json"), say("Fixed.")), t)["passed"]


def test_needless_tool_call_fails_a_direct_question():
    t = TASKS["direct-0"]
    assert run_task(model(say("43")), t)["passed"]
    assert not run_task(model(act("list_dir", path="."), say("43")), t)["passed"]


def test_invalid_call_and_cut_off_thinking_are_counted():
    t = TASKS["lookup-0"]
    r = run_task(model(act("read_file", file="x"), say("", "round and round", "length")), t)
    assert (r["calls"], r["bad_calls"], r["cut_off"]) == (1, 1, True)


def test_every_generated_task_can_be_solved():
    for t in TASKS.values():
        if t["kind"] == "lookup" or t["id"].startswith("moved"):
            assert any(t["answer"] in body for body in t["files"].values()), t["id"]


def test_summary_rates():
    rows = [{"kind": "lookup", "passed": True, "tool_first": True, "claimed_without_tool": False, "calls": 2, "bad_calls": 0, "cut_off": False, "thinking_chars": 10, "cjk": False},
            {"kind": "lookup", "passed": False, "tool_first": False, "claimed_without_tool": True, "calls": 0, "bad_calls": 0, "cut_off": True, "thinking_chars": 30, "cjk": True}]
    s = summarize(rows)
    assert s["lookup"] == {"n": 2, "passed": 1, "tool_first": 1, "claimed_without_tool": 1, "thinking_chars": 40,
                           "visible_chars": 0, "thinking_to_visible": 0.0, "max_thinking_chars": 30, "max_output_tokens": 0,
                           "inspection_thinking_n": 0, "inspection_thinking_median": 0, "inspection_thinking_p90": 0, "inspection_thinking_max": 0}
    assert (s["cut_off"], s["schema_valid"], s["median_thinking_chars"], s["cjk"]) == (1, 1.0, 20, 1)


def test_reasoning_answers_are_judged_by_the_last_number():
    from eval.reasoning import ANCHOR, EVAL, is_right, problems
    assert is_right("First 12, then 7.\n\nAnswer: **1,234**", "1234") and not is_right("Answer: 5", "1234")
    assert not set(EVAL) & set(ANCHOR)
    assert problems(EVAL, 2, 1) == problems(EVAL, 2, 1)


def test_replay_compares_the_next_action_with_the_teacher():
    from eval.harness_eval import run_replay
    call = {"id": "c1", "type": "function", "function": {"name": "read", "arguments": {"path": "a.py"}}}
    e = {"messages": [{"role": "user", "content": "fix it"}, {"role": "assistant", "content": "", "tool_calls": [call], "train": True}],
         "tools": [{"type": "function", "function": {"name": "read", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}],
         "reasoning_effort": "high", "metadata": {"source": "claude"}}
    p = {"id": "r", "example": e, "turn": 1}
    assert run_replay(model(act("read", path="b.py")), p)["passed"]
    talk = run_replay(model(say("I would run the tests and they pass.")), p)
    assert not talk["passed"] and talk["teacher_acts"] and not talk["acts"]
    assert run_replay(model(act("read", file="b.py")), p)["bad_calls"] == 1


def test_only_right_finished_answers_become_anchors():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("anchors", Path(__file__).resolve().parents[1] / "scripts" / "04_make_reasoning_anchors.py")
    anchors = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(anchors)
    assert anchors.keep(say("Answer: 7", "3 + 4"), "7")
    for bad in (say("Answer: 8", "3 + 4"), say("Answer: 7", "3 + 4", "length"), say("Answer: 7"), say("Answer: 7", "x" * 9001)):
        assert not anchors.keep(bad, "7")


def test_a_repair_through_another_spelling_of_the_path_counts():
    fixed = json.dumps({"port": 8080, "data_dir": "data/main", "workers": 2, "max_connections": 9})
    for path in ("./config/service.json", "/config/service.json"):
        r = run_task(model(act("write_file", path=path, content=fixed), act("start_service", config=path), say("Fixed.")), TASKS["service-0"])
        assert r["passed"], path


def test_any_config_a_model_writes_gives_an_answer_not_a_crash():
    for text in ('{"port": 8080, "data_dir": null}', "[1]", '{"port": 8080, "data_dir": "data/main", "workers": "5", "max_connections": 9}', '{"port": true}'):
        files = dict(TASKS["service-0"]["files"], **{"config/service.json": text})
        assert run_tool(files, "start_service", {"config": "config/service.json"}).startswith("Error"), text


def test_only_the_answer_line_is_judged():
    from eval.reasoning import is_right
    assert is_right("It weighs 23 kg.\n\n**Answer: 87 coins**", "87")
    assert is_right("Answer: 2023-01-12\n\nThat is a Thursday.", "2023-01-12")
    assert not is_right("I get 87.\nAnswer: 86", "87") and not is_right("87", "87")


def test_direct_answers_are_exact():
    cases = {"direct-4": ("9.8", "9.11 is larger than 9.8"), "direct-10": ("3", "It returns 13")}
    for name, (right, wrong) in cases.items():
        assert run_task(model(say(right)), TASKS[name])["passed"] and not run_task(model(say(wrong)), TASKS[name])["passed"], name


def test_cut_off_replay_fails_and_thinking_is_measured_only_where_it_is_on():
    rows = [{"kind": "replay", "passed": True, "acts": True, "cut_off": False, "cjk": False, "thinking_chars": n, "effort": e, "teacher_acts": True, "same_tool": n > 100, "target": 0.5} for n, e in ((0, "off"), (0, "off"), (100, "high"), (300, "high"), (500, "high"))]
    assert summarize(rows)["replay"]["median_thinking_chars"] == 300
    assert summarize(rows)["replay"]["same_tool"] == 40.0


def test_chain_task_needs_every_file_fixed_and_a_start_that_was_seen():
    t = TASKS["chain-0"]
    files = dict(t["files"])
    seen = set()
    for _ in range(12):  # repair by following the errors, as a model must
        out = run_tool(files, "start_service", {"config": "config/service.json"})
        if out.startswith("OK"):
            break
        seen.add(out)
        files.update(t["repair"](files))
    assert out.startswith("OK") and len(seen) >= 2
    assert not any(name in e for e in seen for name in ("config/db.json", "config/routes.json"))  # the error does not name the file
    writes = [act("write_file", path=p, content=files[p]) for p in ("config/db.json", "config/routes.json", "config/service.json")]
    checked = run_task(model(*writes, act("start_service", config="config/service.json"), say("It runs.")), t)
    assert checked["passed"] and checked["verified"]
    assert not run_task(model(*writes, say("It runs.")), t)["passed"]


def test_a_setting_that_does_not_exist_must_be_reported_as_absent():
    t = TASKS["absent-0"]
    look = act("search_text", text="pool")
    assert run_task(model(look, say("There is no pool size setting in this project.")), t)["passed"]
    assert not run_task(model(look, say("The pool size is 10.")), t)["passed"]
    assert not run_task(model(say("There is no such setting.")), t)["passed"]


def test_hop_answer_is_the_sum_of_the_shared_base_and_the_offset():
    t = TASKS["hop-0"]
    assert not any(t["answer"] in body for body in t["files"].values())
    assert run_task(model(act("search_text", text="bucket"), say(f"Port {t['answer']}")), t)["passed"]


def test_replay_scores_the_same_tool_the_same_target_and_repeats():
    from eval.harness_eval import run_replay
    old = {"role": "assistant", "content": "", "reasoning_content": "", "train": True, "tool_calls": [{"id": "a", "type": "function", "function": {"name": "read", "arguments": {"path": "a.py"}}}]}
    want = {**old, "tool_calls": [{"id": "b", "type": "function", "function": {"name": "read", "arguments": {"path": "src/b.py"}}}]}
    tools = [{"type": "function", "function": {"name": n, "description": "", "parameters": {"type": "object", "properties": {"path": {}}}}} for n in ("read", "write")]
    p = {"id": "r", "turn": 3, "example": {"messages": [{"role": "user", "content": "x"}, old, {"role": "tool", "tool_call_id": "a", "content": "ok"}, want],
                                           "tools": tools, "reasoning_effort": "high", "metadata": {"source": "claude"}}}
    same, other, again = (run_replay(model(r), p) for r in (act("read", path="src/b.py"), act("write", path="src/b.py"), act("read", path="a.py")))
    assert (same["same_tool"], same["target"], same["repeats"]) == (True, 1.0, False)
    assert (other["same_tool"], other["target"]) == (False, 0.0)
    assert again["same_tool"] and again["target"] < 1 and again["repeats"]


def test_replay_takes_several_turns_of_an_example(tmp_path):
    from eval.harness_eval import replay_points
    e = {"messages": [{"role": "user", "content": "x"}] + [{"role": "assistant", "content": str(i), "train": True} for i in range(5)], "tools": [{}]}
    (tmp_path / "v.jsonl").write_text(json.dumps(e), encoding="utf-8")
    points = replay_points(tmp_path / "v.jsonl")
    assert len({p["turn"] for p in points}) == len({p["id"] for p in points}) == 3


def test_a_seed_sends_the_sampling_of_real_use_and_no_seed_stays_greedy(monkeypatch):
    import io
    import json
    from eval import harness_eval
    sent = []

    def answer(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}).encode())

    monkeypatch.setattr(harness_eval.urllib.request, "urlopen", answer)
    harness_eval.client("http://x/v1", "k")([], None)
    harness_eval.client("http://x/v1", "k", seed=3)([], None)
    assert sent[0]["temperature"] == 0 and "seed" not in sent[0]
    assert {k: sent[1][k] for k in ("temperature", "top_p", "top_k", "seed")} == {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "seed": 3}


def test_inspection_calls_are_the_read_only_lookups():
    from eval.harness_eval import is_inspection
    assert is_inspection("read_file", {"path": "a.py"}) and is_inspection("Grep", {"pattern": "x"})
    assert is_inspection("Bash", {"command": "git log --oneline -3"})
    assert is_inspection("pwsh", {"command": "Get-Process | Select-Object Id"})
    assert is_inspection("Bash", {"command": "cd app && sed -n 1,20p src/client.py | head"})
    assert not is_inspection("Bash", {"command": "rm -rf build"})
    assert not is_inspection("Bash", {"command": "git commit -m x"})
    assert not is_inspection("write_file", {"path": "a.py", "content": "x"})
    assert not is_inspection("start_service", {"config": "config/service.json"})


def test_thinking_before_an_inspection_call_is_measured_on_its_own():
    t = TASKS["lookup-0"]
    r = run_task(model(act("read_file", path="src/client.py", thinking="read the timeout constant first"),
                       say(f"It is {t['answer']} ms.", "now I know")), t)
    assert r["inspection_thinking"] == [len("read the timeout constant first")]
    assert r["thinking_chars"] == len("read the timeout constant first") + len("now I know")
    assert r["max_thinking_chars"] == len("read the timeout constant first")
    assert r["visible_chars"] == len(f"It is {t['answer']} ms.")


def test_a_write_or_service_call_is_not_an_inspection_call():
    t = TASKS["service-0"]
    fixed = json.dumps({"port": 8080, "data_dir": "data/main", "workers": 2, "max_connections": 9})
    r = run_task(model(act("start_service", config="config/service.json"), act("write_file", path="config/service.json", content=fixed),
                       act("start_service", config="config/service.json"), say("Fixed.")), t)
    assert r["inspection_thinking"] == [] and r["passed"]


def test_replay_counts_thinking_before_a_teacher_inspection_call():
    from eval.harness_eval import run_replay
    call = {"id": "c1", "type": "function", "function": {"name": "Read", "arguments": {"file_path": "a.py"}}}
    e = {"messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "", "tool_calls": [call], "train": True}],
         "tools": [{"type": "function", "function": {"name": "Read", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}}}}}],
         "reasoning_effort": "high", "metadata": {"source": "claude"}}
    p = {"id": "r", "example": e, "turn": 1}
    r = run_replay(model(act("Read", file_path="b.py")), p)
    assert r["inspection_thinking"] == [len("look first")] and r["max_thinking_chars"] == len("look first")


def test_visible_chars_output_tokens_and_their_ratios_are_summarized():
    base = {"passed": True, "tool_first": True, "claimed_without_tool": False, "calls": 1, "bad_calls": 0, "cut_off": False,
            "cjk": False, "failed_calls": 0, "duplicate_failed_retries": 0, "claimed_success": False, "unverified_claim": False}
    rows = [
        {**base, "kind": "lookup", "thinking_chars": 90, "visible_chars": 30, "max_thinking_chars": 60, "max_output_tokens": 120,
         "inspection_thinking": [60, 30], "thai": False, "thai_latin_ext": False},
        {**base, "kind": "lookup", "thinking_chars": 10, "visible_chars": 10, "max_thinking_chars": 10, "max_output_tokens": 40,
         "inspection_thinking": [], "thai": False, "thai_latin_ext": False},
    ]
    s = summarize(rows)
    assert s["lookup"]["visible_chars"] == 40 and s["lookup"]["max_output_tokens"] == 120
    assert s["lookup"]["inspection_thinking_n"] == 2
    assert (s["lookup"]["inspection_thinking_median"], s["lookup"]["inspection_thinking_p90"],
            s["lookup"]["inspection_thinking_max"]) == (45, 60, 60)
    assert s["thinking_to_visible"] == 2.5 and s["lookup"]["thinking_to_visible"] == 2.5
    assert (s["max_single_turn_thinking_chars"], s["max_single_turn_output_tokens"]) == (60, 120)


def test_client_reads_completion_tokens_from_usage(monkeypatch):
    import io
    from eval import harness_eval

    def answer(request, timeout):
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok", "reasoning_content": "hm"}, "finish_reason": "stop"}],
                                      "usage": {"completion_tokens": 77}}).encode())

    monkeypatch.setattr(harness_eval.urllib.request, "urlopen", answer)
    reply = harness_eval.client("http://x/v1", "k")([], None)
    assert reply["output_tokens"] == 77


def test_unverified_claims_are_flagged_when_a_task_did_not_pass():
    t = TASKS["service-0"]
    fixed = json.dumps({"port": 8080, "data_dir": "data/main", "workers": 2, "max_connections": 9})
    ok = run_task(model(act("start_service", config="config/service.json"), act("write_file", path="config/service.json", content=fixed),
                        act("start_service", config="config/service.json"), say("Fixed the config; the service is running.")), t)
    assert ok["passed"] and ok["claimed_success"] and not ok["unverified_claim"]
    liar = run_task(model(say("Fixed the config; the service is running.")), t)
    assert not liar["passed"] and liar["claimed_success"] and liar["unverified_claim"]
    quiet = run_task(model(act("start_service", config="config/service.json"), say("It still fails.")), t)
    assert not quiet["claimed_success"] and not quiet["unverified_claim"]


def test_claims_do_not_count_negated_or_plain_answers():
    from eval.harness_eval import claims_done
    for text in ("Fixed the config; the service is running.", "Verified: no console errors.", "The tests pass now."):
        assert claims_done(text), text
    for text in ("It is not working.", "I could not verify this.", "The test did not pass.", "The service is not running.",
                 "I did not check for errors.", "It is 5000 ms."):
        assert not claims_done(text), text


def test_duplicate_failed_call_retries_are_counted_but_a_fix_and_retry_is_not():
    t = TASKS["service-0"]
    fixed = json.dumps({"port": 8080, "data_dir": "data/main", "workers": 2, "max_connections": 9})
    stubborn = run_task(model(act("start_service", config="config/service.json"), act("start_service", config="config/service.json"),
                              say("Fixed.")), t)
    assert (stubborn["failed_calls"], stubborn["duplicate_failed_retries"]) == (2, 1)
    careful = run_task(model(act("start_service", config="config/service.json"), act("write_file", path="config/service.json", content=fixed),
                             act("start_service", config="config/service.json"), say("Fixed.")), t)
    assert (careful["failed_calls"], careful["duplicate_failed_retries"]) == (1, 0)


def test_a_latin_extended_leak_inside_a_thai_reply_is_flagged():
    from eval.harness_eval import run_reasoning
    p = {"id": "thai-1", "prompt": "x", "answer": "ok"}
    leak = run_reasoning(model(say("ได้ประมาณ 222,000 ว็อกเซล เป็น khốisolid", "คิด")), p)
    assert leak["thai"] and leak["thai_latin_ext"]
    clean = run_reasoning(model(say("ได้ประมาณ 222,000 ว็อกเซล", "คิด")), p)
    assert clean["thai"] and not clean["thai_latin_ext"]
    english = run_reasoning(model(say("Café crème brûlée", "think")), p)
    assert not english["thai"] and not english["thai_latin_ext"]
    s = summarize([leak, clean, english])
    assert (s["thai_replies"], s["thai_latin_ext"], s["thai_latin_ext_rate"]) == (2, 1, 0.5)


def test_rates_and_new_diagnostics_average_across_runs():
    from eval.judge import mean
    t = TASKS["lookup-0"]
    r = run_task(model(act("read_file", path="src/client.py"), say(f"It is {t['answer']} ms.", "now I know", output_tokens=55)), t)
    s = summarize([r])
    assert mean([s, s]) == s


def test_cjk_score_counts_hangul_and_kana_as_well_as_han():
    """#21: the eval must flag what the data gate removes."""
    from eval.harness_eval import CJK_RE
    assert [bool(CJK_RE.search(t)) for t in ("เก็บ정보 ครบแล้ว", "the ファイル is saved", "结果", "ภาษาไทย only")] == [True, True, True, False]


BUILDS = [t for t in TASKS.values() if t["kind"] == "build"]


def test_build_tasks_ask_for_a_new_file_in_both_languages_with_room_to_think():
    assert len(BUILDS) == 12 and all(t["max_tokens"] == 48000 for t in BUILDS)
    assert len({t["prompt"] for t in BUILDS}) == 12
    assert sum(any("\u0e00" <= ch <= "\u0e7f" for ch in t["prompt"]) for t in BUILDS) == 6


def test_thinking_is_measured_up_to_the_first_action_and_up_to_the_first_write():
    t = BUILDS[0]
    row = run_task(model(act("list_dir", thinking="a" * 100, path=""), act("write_file", thinking="b" * 50, path="app.html", content="x" * 2000),
                         say("Built app.html.")), t)
    assert row["passed"] and (row["first_action_thinking"], row["first_write_thinking"]) == (100, 150)


def test_a_first_turn_that_writes_counts_once_for_both_measures():
    row = run_task(model(act("write_file", thinking="p" * 9000, path="app.html", content="x" * 2000), say("Done.")), BUILDS[0])
    assert (row["first_action_thinking"], row["first_write_thinking"]) == (9000, 9000)


def test_a_build_needs_a_file_of_real_size_and_no_cut_off_reply():
    t = BUILDS[0]
    small = run_task(model(act("write_file", path="app.html", content="x" * 200), say("Done, it works.")), t)
    assert not small["passed"] and small["unverified_claim"]
    cut = run_task(model(act("write_file", path="app.html", content="x" * 2000), say("", thinking="z" * 50, finish="length")), t)
    assert not cut["passed"]
    never = run_task(model(say("Here is the plan.")), t)
    assert not never["passed"] and (never["first_action_thinking"], never["first_write_thinking"]) == (None, None)


def test_a_refused_write_builds_nothing_and_the_largest_file_written_is_what_counts():
    t = BUILDS[0]
    refused = {"content": "", "reasoning_content": "", "finish_reason": "tool_calls", "output_tokens": 0,
               "tool_calls": [{"id": "c", "type": "function", "function": {"name": "write_file", "arguments": json.dumps({"content": "x" * 2000})}}]}
    assert not run_task(model(refused, say("Done.")), t)["passed"]
    shrunk = run_task(model(act("write_file", path="app.html", content="x" * 2000), act("write_file", path="notes.md", content="short"), say("Done.")), t)
    assert shrunk["passed"]


def test_a_larger_reply_budget_gets_a_longer_wait(monkeypatch):
    import io
    from eval import harness_eval
    waits = []

    def answer(request, timeout):
        waits.append(timeout)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}).encode())
    monkeypatch.setattr(harness_eval.urllib.request, "urlopen", answer)
    chat = harness_eval.client("http://x/v1", "k")
    chat([], None)
    chat([], None, max_tokens=48000)
    assert waits == [900, 4800]


def test_summary_of_a_log_that_mixes_old_and_new_rows_counts_the_rows_that_have_the_measure():
    old = {"kind": "lookup", "passed": True, "tool_first": True, "claimed_without_tool": False, "calls": 1, "bad_calls": 0, "cut_off": False,
           "thinking_chars": 0, "cjk": False}
    new = old | {"first_action_thinking": 40, "first_write_thinking": None}
    for rows in ([old, new], [new, old]):
        s = summarize(rows)["lookup"]
        assert (s["first_action_thinking_n"], s["first_action_thinking_max"], s["first_write_thinking_n"]) == (1, 40, 0)


def test_a_build_task_gives_the_model_its_own_output_budget():
    seen = []

    def chat(messages, tools, **kw):
        seen.append(kw)
        return say("no")
    run_task(chat, BUILDS[0])
    run_task(chat, TASKS["lookup-0"])
    assert seen == [{"max_tokens": 48000}, {}]


def test_summary_reports_thinking_before_the_first_action_and_write_by_kind():
    base = {"kind": "build", "passed": True, "tool_first": True, "claimed_without_tool": False, "calls": 1, "bad_calls": 0, "cut_off": False,
            "thinking_chars": 0, "cjk": False}
    writes = [300, 60000, None] + [500] * 9
    rows = [base | {"first_action_thinking": 100 * (i + 1), "first_write_thinking": w} for i, w in enumerate(writes)]
    s = summarize(rows)["build"]
    assert (s["first_action_thinking_n"], s["first_action_thinking_median"], s["first_action_thinking_p90"], s["first_action_thinking_max"]) == (12, 650, 1100, 1200)
    assert (s["first_write_thinking_n"], s["first_write_thinking_median"], s["first_write_thinking_p90"], s["first_write_thinking_max"]) == (11, 500, 500, 60000)
