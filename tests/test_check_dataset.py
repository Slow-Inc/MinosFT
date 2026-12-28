"""The pre-training dataset check catches empty thinking blocks in thinking-mode context."""
from train.check_dataset import empty_thinking_turns


def example(*messages, effort="high"):
    return {"messages": list(messages), "reasoning_effort": effort}


def assistant(text="", think="thought", tool_calls=None):
    m = {"role": "assistant", "content": text, "reasoning_content": think}
    if tool_calls:
        m["tool_calls"] = tool_calls
    return m


def test_a_thought_free_example_is_not_checked():
    e = example({"role": "user", "content": "hello"}, assistant("hi", ""), effort="off")
    assert empty_thinking_turns(e) == []


def test_an_empty_thinking_turn_in_thinking_mode_context_is_reported():
    e = example(
        {"role": "user", "content": "fix the test"},
        assistant("", "", [{"id": "c1", "type": "function", "function": {"name": "read", "arguments": {}}}]),
        {"role": "tool", "tool_call_id": "c1", "content": "ok"},
        assistant("fixed it", "the assertion was stale"),
    )
    assert empty_thinking_turns(e) == [1]


def test_all_non_empty_thoughts_in_thinking_mode_pass():
    e = example({"role": "user", "content": "fix the test"}, assistant("done", "checked the issue"))
    assert empty_thinking_turns(e) == []
