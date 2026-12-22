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


def act(name, **args):
    return {"content": "", "reasoning_content": "look first", "finish_reason": "tool_calls",
            "tool_calls": [{"id": "c", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def say(text, thinking="", finish="stop"):
    return {"content": text, "reasoning_content": thinking, "finish_reason": finish, "tool_calls": []}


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
        if "starts" not in t and t["kind"] != "direct":
            assert any(t["answer"] in body for body in t["files"].values()), t["id"]


def test_summary_rates():
    rows = [{"kind": "lookup", "passed": True, "tool_first": True, "claimed_without_tool": False, "calls": 2, "bad_calls": 0, "cut_off": False, "thinking_chars": 10, "cjk": False},
            {"kind": "lookup", "passed": False, "tool_first": False, "claimed_without_tool": True, "calls": 0, "bad_calls": 0, "cut_off": True, "thinking_chars": 30, "cjk": True}]
    s = summarize(rows)
    assert s["lookup"] == {"n": 2, "passed": 1, "tool_first": 1, "claimed_without_tool": 1}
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
    rows = [{"kind": "replay", "passed": True, "acts": True, "cut_off": False, "cjk": False, "thinking_chars": n, "effort": e} for n, e in ((0, "off"), (0, "off"), (100, "high"), (300, "high"), (500, "high"))]
    assert summarize(rows)["replay"]["median_thinking_chars"] == 300
