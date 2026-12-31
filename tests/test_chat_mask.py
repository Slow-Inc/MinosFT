"""Labels must cover assistant text only: tool results are their own turns in the Qwen4 template (#12)."""
import pytest

from train.chat_mask import ADAPTER_MODULES, IGNORE, adapters, assistant_labels, encode, picture_faults, picture_pads, picture_types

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


def test_probe_speed_leaves_out_both_compile_steps():
    from train.chat_mask import probe_seconds_per_token
    # five steps; step 1 ends at t=100, step 2 at t=120, then 4 seconds a step. Each step consumes two examples.
    step_ends = [100.0, 120.0, 124.0, 128.0, 132.0]
    tokens = [1000, 1000, 1000, 1000, 100, 100, 150, 150, 250, 250]  # steps 3..5 use the last six examples (1000 tokens)
    assert probe_seconds_per_token(step_ends, tokens, accumulate=2) == pytest.approx(12.0 / 1000.0)
    with pytest.raises(ValueError, match="3 steps"):
        probe_seconds_per_token(step_ends[:2], tokens, accumulate=2)
    with pytest.raises(ValueError, match="no examples"):
        probe_seconds_per_token(step_ends, tokens[:4], accumulate=2)


THINK, CLOSE = 4, 5


def test_a_long_turn_is_taught_by_its_start_and_its_end():
    from train.chat_mask import focus
    ids = turn(ASSISTANT, THINK, CLOSE, *range(100, 120)) + turn(ASSISTANT, THINK, CLOSE, 60, 61)
    labels = focus(assistant_labels(ids, HEADER, END), CLOSE, head=4, tail=2)
    assert [x for x in labels if x != IGNORE] == [THINK, CLOSE, 100, 101, 102, 103, 119, END, THINK, CLOSE, 60, 61, END]
    assert labels[3 + 2 + 4] == IGNORE and len(labels) == len(ids)


def test_only_a_long_shell_call_is_taught_by_its_start_and_its_end():
    """#100: the file that a shell call writes is 38% of what v3.1 teaches; the file of a Write or an Edit is the work itself."""
    from train.chat_mask import focus
    CALL = 6
    # The template writes a call straight after the thinking when the turn says nothing (the second turn here)
    ids = turn(ASSISTANT, THINK, CLOSE, NL, CALL, *range(100, 120), CALL, *range(200, 220)) + turn(ASSISTANT, THINK, CLOSE, CALL, *range(300, 320))
    labels = focus(assistant_labels(ids, HEADER, END), CLOSE, tail=2, call_id=CALL, shell_head=4, shell=[True, False, True])
    assert [x for x in labels if x != IGNORE] == [THINK, CLOSE, NL, CALL, 100, 101, 102, 118, 119, CALL, *range(200, 220), END,
                                                  THINK, CLOSE, CALL, 300, 301, 302, 319, END]
    with pytest.raises(ValueError, match="3 calls"):  # one flag for each call of the taught turns, in their order
        focus(assistant_labels(ids, HEADER, END), CLOSE, call_id=CALL, shell_head=4, shell=[True])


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


class Words:
    """Stands in for the Qwen4 tokenizer: one id for each word, and the turns laid out as its chat template lays them out."""

    def __init__(self):
        self.ids = {}

    def convert_tokens_to_ids(self, token):
        return self.ids.setdefault(token, len(self.ids) + 1)

    def apply_chat_template(self, messages, tools=None, reasoning_effort=None, tokenize=False):
        def body(m):
            content = m["content"]
            if not isinstance(content, str):
                content = " ".join(p["text"] if p["type"] == "text" else "<|vision_start|> <|image_pad|> <|vision_end|>" for p in content)
            if m["role"] != "assistant":
                return content
            calls = " ".join(f"<tool_call> <function={c['function']['name']}> {c['function']['arguments']['text']} </tool_call>"
                             for c in m.get("tool_calls") or [])
            return f"<think> {m['reasoning_content']} </think> {content} {calls}"
        return " ".join(f"<|im_start|>{m['role']}\n {body(m)} <|im_end|>" for m in messages)

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": [self.convert_tokens_to_ids(word) for word in text.split()]}

    def taught(self, row):
        words = {i: word for word, i in self.ids.items()}
        return " ".join(words[x] for x in row["labels"] if x != IGNORE)


def _says(think, content, train=True, **calls):
    return {"role": "assistant", "reasoning_content": think, "content": content, "train": train, "tool_calls": [
        {"id": name, "type": "function", "function": {"name": name, "arguments": {"text": text}}} for name, text in calls.items()]}


def test_a_picture_becomes_its_pads_after_the_text_of_its_message_and_is_never_taught():
    """#100: 03 leaves `images` on a tool message; the template takes each as a block, and the processor makes pads of it."""
    tok = Words()
    example = {"messages": [{"role": "user", "content": "check the icon"}, _says("look", "", Read="icon.png"),
                            {"role": "tool", "tool_call_id": "Read", "content": "saved", "images": [{"path": "a.jpg", "width": 96, "height": 80}]},
                            _says("it is fine", "done")], "tools": [], "reasoning_effort": "high"}
    row = encode(example, tok)
    start, pad, stop, saved = (tok.convert_tokens_to_ids(t) for t in ("<|vision_start|>", "<|image_pad|>", "<|vision_end|>", "saved"))
    at = row["input_ids"].index(saved)
    assert row["input_ids"][at:at + 75] == [saved, start, *[pad] * 72, stop] and row["input_ids"].count(pad) == 72
    assert all(label == IGNORE for i, label in zip(row["input_ids"], row["labels"]) if i in (start, pad, stop))
    assert tok.taught(row) == "<think> look </think> <tool_call> <function=Read> icon.png </tool_call> <|im_end|> <think> it is fine </think> done <|im_end|>"


def test_the_file_of_a_write_is_taught_whole_and_the_script_in_a_shell_call_by_its_ends():
    tok, long = Words(), " ".join(f"w{n}" for n in range(40))
    example = {"messages": [{"role": "user", "content": "build it"}, _says("plan", "", Bash=long, Write=long)], "tools": [], "reasoning_effort": "high"}
    ends = " ".join(f"w{n}" for n in range(25, 40))
    assert tok.taught(encode(example, tok, shell_head=4)) == (
        f"<think> plan </think> <tool_call> <function=Bash> w0 w1 {ends} </tool_call> <tool_call> <function=Write> {long} </tool_call> <|im_end|>")
    assert tok.taught(encode(example, tok)).count("w12") == 2  # without the limit, both are whole


@pytest.mark.parametrize("width, height, pads", [
    (1024, 768, 768), (1024, 576, 576),  # already whole patches
    (1000, 700, 682),                    # each side goes to the nearest 32, not up: 992 x 704
    (96, 80, 72), (48, 48, 64), (300, 60, 72), (34, 1024, 88),  # a small picture is enlarged to 65,536 pixels or more
])
def test_a_picture_costs_what_the_processor_of_the_model_gives_it(width, height, pads):
    """The pads are those of `smart_resize` in transformers' Qwen2VL image processor, which Qwen4-35B-A3B uses with a
    patch of 16, a merge of 2 and at least 65,536 pixels (#100). The values here were computed with that function."""
    assert picture_pads(width, height) == pads


def test_a_picture_that_is_not_the_file_that_was_recorded_is_reported(tmp_path):
    """The size on disk decides how many pads the processor makes; 03 counted the size that 02 recorded (#100)."""
    from PIL import Image
    Image.new("RGB", (96, 80)).save(tmp_path / "a.jpg")
    shows = lambda *pictures: {"messages": [{"role": "tool", "content": "", "images": [{"path": p, "width": w, "height": h} for p, w, h in pictures]}]}
    assert picture_faults(shows(("a.jpg", 96, 80)), tmp_path) == []
    assert picture_faults(shows(("a.jpg", 64, 64), ("b.jpg", 96, 80)), tmp_path) == ["a.jpg: 96x80 on disk, 64x64 recorded", "b.jpg: no file"]


def test_the_pads_of_a_picture_are_marked_as_picture_tokens_and_the_text_is_not():
    """The model places a picture's tokens by `mm_token_type_ids` and refuses pictures without them (#100)."""
    PAD, OPEN, SHUT = 7, 8, 9
    ids = [1, OPEN, PAD, PAD, PAD, PAD, SHUT, 2, OPEN, PAD, PAD, SHUT, 3]
    assert picture_types(ids, PAD, [[1, 4, 4], [1, 2, 4]]) == [0, 0, 1, 1, 1, 1, 0, 0, 0, 1, 1, 0, 0]


@pytest.mark.parametrize("grids", [[[1, 4, 4], [1, 2, 6]], [[1, 4, 4]], [[1, 4, 4], [1, 2, 4], [1, 2, 2]]])
def test_pads_that_are_not_those_the_image_processor_made_of_the_pictures_stop_the_step(grids):
    """Four vision patches are one pad. Features of another length than the pads would be an error deep in the model."""
    PAD, OPEN, SHUT = 7, 8, 9
    with pytest.raises(ValueError, match=r"\[4, 2\]"):
        picture_types([1, OPEN, PAD, PAD, PAD, PAD, SHUT, 2, OPEN, PAD, PAD, SHUT, 3], PAD, grids)


def test_an_adapter_outside_the_text_model_is_named_and_not_counted():
    """The multi-token head has modules named as those of the text model; llama.cpp loads an adapter of the text model only (#100)."""
    text = "base_model.model.model.language_model.layers.{}.{}.lora_{}.default.weight"
    names = [text.format(n, kind, side) for n in range(2) for kind in ("linear_attn.in_proj_qkv", "self_attn.q_proj") for side in "AB"]
    head = ["base_model.model.mtp.layers.0.self_attn.q_proj.lora_A.default.weight", "base_model.model.mtp.layers.0.self_attn.q_proj.lora_B.default.weight"]
    assert adapters(names + head) == ({"in_proj_qkv": 2, "q_proj": 2}, head)
    assert sum(ADAPTER_MODULES.values()) == 130  # the weight index of the 4-bit repository, read 2026-12-26


def test_the_layers_kept_in_host_ram_are_a_count_or_left_to_unsloth():
    from train.chat_mask import offload_layers
    assert offload_layers("auto") == "auto"
    assert offload_layers("0") == 0  # every layer on the card: 2.7 ms a token on an A40, against 4.2 with "auto" (#100)
    assert offload_layers("12") == 12


@pytest.mark.parametrize("text", ["-1", "half", "", "1.5"])
def test_a_value_that_is_no_layer_count_is_refused_before_the_weights_are_loaded(text):
    from train.chat_mask import offload_layers
    with pytest.raises(ValueError, match="offload"):
        offload_layers(text)


def test_thinking_only_masks_response_and_tool_calls_for_val_loss_thinking():
    from train.chat_mask import focus
    tok = Words()
    example = {"messages": [{"role": "user", "content": "fix bug"}, _says("check trace first", "fixed", Edit="a.py")],
               "tools": [], "reasoning_effort": "high"}
    row = encode(example, tok, thinking_only=True)
    assert tok.taught(row) == "<think> check trace first </think>"
    ids = turn(ASSISTANT, THINK, 70, 71, CLOSE, 60, 61)
    assert [x for x in focus(assistant_labels(ids, HEADER, END), CLOSE, thinking_only=True) if x != IGNORE] == [THINK, 70, 71, CLOSE]


def test_sad_segment_weights_assign_reason_and_act_weights():
    from train.chat_mask import segment_weights
    ids = turn(USER, 50) + turn(ASSISTANT, THINK, 70, CLOSE, 60, 61)
    labels = assistant_labels(ids, HEADER, END)
    w = segment_weights(labels, CLOSE, reason_weight=0.7, act_weight=1.0)
    assert len(w) == len(labels)
    # USER turn + assistant header are IGNORE -> 0.0; THINK..CLOSE -> 0.7; 60, 61, END -> 1.0
    assert [x for x in w if x > 0] == [0.7, 0.7, 0.7, 1.0, 1.0, 1.0]
    tok = Words()
    example = {"messages": [{"role": "user", "content": "hi"}, _says("plan", "ok")], "tools": [], "reasoning_effort": "high"}
    row_unweighted = encode(example, tok)
    assert "loss_weights" not in row_unweighted
    row_weighted = encode(example, tok, reason_weight=0.7, act_weight=1.0)
    assert "loss_weights" in row_weighted and len(row_weighted["loss_weights"]) == len(row_weighted["input_ids"])
    assert [x for x in row_weighted["loss_weights"] if x > 0] == [0.7, 0.7, 0.7, 1.0, 1.0]



def test_a_turn_with_no_thinking_gives_the_thinking_loss_nothing():
    """#110: an `off` example is rendered with `<think></think>`; the two tags alone are no thinking to score."""
    from train.chat_mask import focus
    ids = turn(USER, 50) + turn(ASSISTANT, THINK, CLOSE, 60, 61) + turn(USER, 51) + turn(ASSISTANT, THINK, 70, CLOSE, 62)
    labels = focus(assistant_labels(ids, HEADER, END), CLOSE, thinking_only=True)
    assert [x for x in labels if x != IGNORE] == [THINK, 70, CLOSE]


def test_order_training_examples_puts_heaviest_picture_and_longest_rows_in_step_one():
    """#120: Step 1 must exercise worst-case multimodal + 32k VRAM peak (v4 had 47.8 GiB step 1 vs 76.0 GiB mid-run)."""
    from train.chat_mask import order_training_examples

    rows = [
        {"input_ids": [0] * 32765, "pictures": []},
        {"input_ids": [0] * 32763, "pictures": []},
        {"input_ids": [0] * 32760, "pictures": []},
        {"input_ids": [0] * 32710, "pictures": ["a", "b", "c", "d"]},
        {"input_ids": [0] * 32336, "pictures": ["1", "2", "3", "4", "5", "6"]},
        {"input_ids": [0] * 500, "pictures": []},
        {"input_ids": [0] * 400, "pictures": []},
        {"input_ids": [0] * 300, "pictures": []},
    ]
    ordered = order_training_examples(rows, accumulate=4, seed=3407, balance_lengths=False)
    assert len(ordered) == len(rows)
    assert {id(r) for r in ordered} == {id(r) for r in rows}
    step1_lens_pics = {(len(r["input_ids"]), len(r["pictures"])) for r in ordered[:4]}
    assert (32710, 4) in step1_lens_pics  # longest picture row
    assert (32336, 6) in step1_lens_pics  # most-pictures long row
    assert (32765, 0) in step1_lens_pics  # longest text row


def test_order_training_examples_balance_lengths_flattens_step_token_variance():
    """#120: length-balanced strata prevent all-short language steps and 100x token swings across optimizer steps."""
    from train.chat_mask import order_training_examples

    rows = [{"input_ids": [0] * (200 if i < 16 else 30000 if i >= 48 else 8000), "pictures": []} for i in range(64)]
    balanced = order_training_examples(rows, accumulate=4, seed=3407, balance_lengths=True)
    assert len(balanced) == len(rows)
    assert {id(r) for r in balanced} == {id(r) for r in rows}
    step_totals = [sum(len(r["input_ids"]) for r in balanced[s : s + 4]) for s in range(4, len(balanced), 4)]
    assert min(step_totals) >= 24000  # no all-short (800-token) step
    assert max(step_totals) <= 50000  # no all-30k (120,000-token) step after step 1
