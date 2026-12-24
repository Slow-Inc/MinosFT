import copy

from eval.judge import judge

BASE = {"lookup": {"n": 24, "passed": 20, "thinking_chars": 500}, "recovery": {"n": 30, "passed": 25, "thinking_chars": 300},
        "hard": {"n": 28, "passed": 15, "thinking_chars": 200}, "direct": {"n": 12, "passed": 12},
        "reasoning": {"n": 32, "passed": 28}, "replay": {"n": 50, "passed": 40, "same_tool": 70.0, "long_thinking": 3},
        "cut_off": 2, "cjk": 0, "schema_valid": 0.99}


def after(**changes):
    new = copy.deepcopy(BASE)
    new["replay"].update(same_tool=75.0)
    new["hard"].update(passed=18)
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
    assert failed(after(reasoning__passed=26, direct__passed=11, schema_valid=0.98, hard__thinking_chars=400)) == []


def test_each_criterion_fails_alone_just_past_its_limit():
    past = {1: {"lookup__passed": 19}, 2: {"replay__same_tool": 74.9}, 3: {"hard__thinking_chars": 401}, 4: {"reasoning__passed": 25},
            5: {"direct__passed": 10}, 6: {"schema_valid": 0.979}, 7: {"cjk": 1}, 8: {"hard__passed": 17}}
    for number, change in past.items():
        assert failed(after(**change)) == [number], number


def test_a_score_that_starts_near_the_top_must_only_not_fall():
    base = copy.deepcopy(BASE)
    base["replay"]["same_tool"], base["hard"]["passed"] = 95.0, 26
    good = {"replay__same_tool": 95.0, "hard__passed": 26}
    assert failed(after(**good), base) == []
    assert failed(after(**good | {"replay__same_tool": 94.9}), base) == [2] and failed(after(**good | {"hard__passed": 25}), base) == [8]


def test_calling_tools_where_the_teacher_talks_fails_the_second_criterion():
    assert failed(after(replay__passed=39)) == [2] and failed(after(replay__long_thinking=4)) == [3]


def test_runs_over_different_items_are_refused():
    import pytest
    with pytest.raises(SystemExit):
        judge(BASE, after(lookup__n=23))


def test_several_runs_are_judged_on_their_mean():
    from eval.judge import mean
    low, high = after(replay__same_tool=74.0), after(replay__same_tool=76.0)
    both = mean([low, high])
    assert both["replay"]["same_tool"] == 75.0 and both["replay"]["n"] == 50
    assert failed(low) == [2] and failed(both) == []


def test_runs_that_differ_in_build_tasks_are_refused():
    """cut_off, cjk and schema_valid are totals over every task, so a base run from before the build tasks cannot be compared."""
    import pytest
    with pytest.raises(SystemExit):
        judge(BASE, after(build={"n": 12, "passed": 3}))
    with_builds = BASE | {"build": {"n": 12, "passed": 2}}
    assert not any(n for n, (ok, _) in judge(with_builds, after(build={"n": 12, "passed": 3})).items() if not ok)
