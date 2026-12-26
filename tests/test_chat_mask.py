"""Labels must cover assistant text only: tool results are their own turns in the Qwen4 template (#12)."""
import pytest

from train.chat_mask import IGNORE, assistant_labels, encode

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


THINK, CLOSE = 4, 5


def test_a_long_turn_is_taught_by_its_start_and_its_end():
    from train.chat_mask import focus
    ids = turn(ASSISTANT, THINK, CLOSE, *range(100, 120)) + turn(ASSISTANT, THINK, CLOSE, 60, 61)
    labels = focus(assistant_labels(ids, HEADER, END), CLOSE, head=4, tail=2)
    assert [x for x in labels if x != IGNORE] == [THINK, CLOSE, 100, 101, 102, 103, 119, END, THINK, CLOSE, 60, 61, END]
    assert labels[3 + 2 + 4] == IGNORE and len(labels) == len(ids)


def test_thinking_can_stay_in_the_text_without_being_taught():
    from train.chat_mask import focus
    ids = turn(ASSISTANT, THINK, 70, 71, CLOSE, 60) + turn(ASSISTANT, THINK, 72, CLOSE, 61)
    labels = focus(assistant_labels(ids, HEADER, END), CLOSE, thinking=False)
    assert [x for x in labels if x != IGNORE] == [60, END, 61, END]


def test_every_call_of_a_long_turn_keeps_its_own_start():
    from train.chat_mask import focus
    CALL = 6
    ids = turn(ASSISTANT, THINK, CLOSE, 50, CALL, *range(100, 120), CALL, *range(200, 220))
    labels = focus(assistant_labels(ids, HEADER, END), CLOSE, head=3, tail=1, call_id=CALL)
    assert [x for x in labels if x != IGNORE] == [THINK, CLOSE, 50, CALL, 100, 101, 119, CALL, 200, 201, END]


def test_an_example_with_a_picture_is_refused_until_the_trainer_can_show_it():
    """#99 writes `images` on a message; rendered as text only, the turn after it would be taught to describe what it cannot see (#100)."""
    example = {"messages": [{"role": "user", "content": "check the page"},
                            {"role": "tool", "tool_call_id": "c1", "content": "", "images": [{"path": "a.jpg", "width": 64, "height": 64}]}],
               "tools": [], "reasoning_effort": "high"}
    with pytest.raises(ValueError, match="images"):
        encode(example, tok=None)
