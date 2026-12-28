"""The measure of #109: how often a sentence comes again inside one block of thinking."""
from eval.repetition import sentence_repeats, split_reply


def test_a_sentence_written_three_times_is_counted_three_times():
    plan = "I'm going to start by scaffolding the project with the tools I have."
    other = "Then the facade generator needs its own module and a small test."
    assert sentence_repeats(f"{plan} {other}\n{plan}\n\n{plan}") == {"sentences": 4, "distinct": 2, "top": 3}


def test_short_sentences_are_not_counted():
    assert sentence_repeats("Okay. Okay. Okay. Done.") == {"sentences": 0, "distinct": 0, "top": 0}


def test_text_without_repeats_has_top_one():
    text = "The dependencies are installed and the dev server answers on its port. Next I write the page component with the three views."
    assert sentence_repeats(text) == {"sentences": 2, "distinct": 2, "top": 1}


def test_a_reply_is_split_at_the_end_of_its_thinking():
    assert split_reply("I should list the files first.\n</think>\n\n<tool_call>ls</tool_call><|im_end|>") == (
        "I should list the files first.", "<tool_call>ls</tool_call>", True)


def test_a_reply_that_never_closes_its_thinking_has_no_answer():
    assert split_reply("I'm planning the layout. I'm planning the layout.") == ("I'm planning the layout. I'm planning the layout.", "", False)
