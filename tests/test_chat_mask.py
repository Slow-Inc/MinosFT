"""Labels must cover assistant text only: tool results are their own turns in the Qwen4 template (#12)."""
import pytest

from train.chat_mask import IGNORE, assistant_labels

START, END, NL = 1, 2, 3
SYSTEM, USER, ASSISTANT, TOOL = 10, 11, 12, 13
HEADER = [START, ASSISTANT, NL]


def turn(role, *body):
    return [START, role, NL, *body, END, NL]


def test_tool_result_between_two_assistant_turns_gets_no_label():
    ids = turn(USER, 50) + turn(ASSISTANT, 60, 61) + turn(TOOL, 70, 71) + turn(ASSISTANT, 62)
    labels = assistant_labels(ids, HEADER, END)
    assert [x for x in labels if x != IGNORE] == [60, 61, END, 62, END]
    assert len(labels) == len(ids)


def test_turn_cut_by_the_length_limit_keeps_its_labels():
    ids = turn(SYSTEM, 40) + [START, ASSISTANT, NL, 60, 61]
    assert assistant_labels(ids, HEADER, END) == [IGNORE] * 9 + [60, 61]


def test_no_assistant_turn_gives_no_labels():
    assert set(assistant_labels(turn(USER, 50), HEADER, END)) == {IGNORE}


def test_only_flagged_turns_get_labels():
    ids = turn(ASSISTANT, 60) + turn(TOOL, 70) + turn(ASSISTANT, 61)
    assert [x for x in assistant_labels(ids, HEADER, END, [False, True]) if x != IGNORE] == [61, END]


def test_flags_that_do_not_match_the_text_are_refused():
    with pytest.raises(ValueError):
        assistant_labels(turn(ASSISTANT, 60), HEADER, END, [True, True])


def test_epochs_are_lowered_to_the_time_there_is():
    from train.chat_mask import epochs_that_fit
    assert epochs_that_fit(minutes=100, seconds_per_token=0.001, tokens=2_000_000, most=2) == 2
    assert epochs_that_fit(minutes=50, seconds_per_token=0.001, tokens=2_000_000, most=2) == 1.5
