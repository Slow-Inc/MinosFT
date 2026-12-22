import copy

from eval.judge import judge

BASE = {"lookup": {"n": 24, "passed": 20}, "recovery": {"n": 30, "passed": 25}, "direct": {"n": 12, "passed": 12},
        "reasoning": {"n": 32, "passed": 28}, "replay": {"n": 50, "passed": 40, "median_thinking_chars": 1000},
        "cut_off": 2, "cjk": 0, "schema_valid": 0.99}


def after(**changes):
    new = copy.deepcopy(BASE)
    new["replay"].update(passed=43, median_thinking_chars=800)
    for key, value in changes.items():
        kind, _, field = key.partition("__")
        if field:
            new[kind][field] = value
        else:
            new[kind] = value
    return new


def failed(new, base=BASE):
    return [number for number, (ok, _) in judge(base, new).items() if not ok]


def test_a_run_at_every_limit_passes():
    assert failed(after(reasoning__passed=26, direct__passed=11, schema_valid=0.98)) == []


def test_each_criterion_fails_alone_just_past_its_limit():
    past = {1: {"lookup__passed": 19}, 2: {"replay__passed": 42}, 3: {"replay__median_thinking_chars": 801}, 4: {"reasoning__passed": 25},
            5: {"direct__passed": 10}, 6: {"schema_valid": 0.979}, 7: {"cjk": 1}}
    for number, change in past.items():
        assert failed(after(**change)) == [number], number


def test_replay_that_starts_at_95_percent_must_only_not_fall():
    base = copy.deepcopy(BASE)
    base["replay"]["passed"] = 48
    assert failed(after(replay__passed=48), base) == [] and failed(after(replay__passed=47), base) == [2]


def test_runs_over_different_items_are_refused():
    import pytest
    with pytest.raises(SystemExit):
        judge(BASE, after(lookup__n=23))
