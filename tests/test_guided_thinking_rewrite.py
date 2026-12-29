"""Unit and integration tests for the MinosFT v5 autonomous blind-roleplay distillation system."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.v5_distill.blindness import (
    BlindnessViolationError,
    assert_teacher_blind,
    find_blindness_leaks,
    sanitize_obj_for_blind_teacher,
    sanitize_text_for_blind_teacher,
)
from scripts.v5_distill.extractor import (
    build_causal_turn_context,
    compute_session_id,
    extract_queue,
    make_turn_key,
)
from scripts.v5_distill.gates import (
    detect_list_enumeration_loop,
    detect_unexpected_scripts,
    run_tier1_gates,
)
from scripts.v5_distill.pipeline import (
    AdaptiveConcurrencyController,
    PipelineConfig,
    apply_accepted_rewrites,
    clean_stage1_residual_leaks,
    export_stage2_batch,
    run_pipeline,
    verify_blindness_on_queue,
    verify_stage2_batch,
)
from scripts import colab_stage2_batch as colab_s2
from scripts.v5_distill.prompts import (
    JUDGE_SYSTEM_PROMPT,
    STAGE2_SYSTEM_PROMPT,
    STAGE1_SYSTEM_PROMPT,
    build_stage1_dev_qa_messages,
    build_stage1_messages,
    build_stage1_style_normalize_messages,
    build_stage2_messages,
    is_guardrail_refusal,
    normalize_judge_result,
    parse_json_object,
)
from scripts.v5_distill.providers import ClaudeCLIBlindClient, MockProvider, OpenCodeCLIClient, ProviderResponse


# ---------------------------------------------------------------------------
# 1. 4-Layer Teacher Blindness & Identity Isolation Tests
# ---------------------------------------------------------------------------


def test_sanitizer_neutralizes_all_real_v7_identity_leaks():
    dirty = (
        "In `<REPO>/Fable 5.2\\Benchmark\\f06 - Node.js` and `<REPO>/Opus 5.6\\Reasoning-Benchmark\\r05`.\n"
        "Check `<WORKSPACE>/.claude/projects/D--Github-Claude-Creativity-Benchmark/memory/` and CLAUDE.md.\n"
        "Call mcp__claude-in-chrome__tabs_context_mcp and mcp__claude-artifacts__guide.\n"
        "Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>\n"
        "Claude-Session: https://claude.ai/code/session_abc123\n"
        "Generated with [Claude Code](https://claude.com/claude-code)\n"
        "CLAUDE_CODE_NO_MODEL_FALLBACK=1 model=claude-opus-5-6 claude-fable-5-2 minosft-probe\n"
        "showThinkingSummaries: true"
    )
    clean = sanitize_text_for_blind_teacher(dirty)
    assert find_blindness_leaks(clean) == []
    assert "AGENTS.md" in clean
    assert "mcp__browser__tabs_context_mcp" in clean
    assert "mcp__artifacts__guide" in clean
    assert "anthropic" not in clean.lower()
    assert "opus 5.6" not in clean.lower()
    assert "fable 5.2" not in clean.lower()
    assert "minosft" not in clean.lower()


def test_sanitizer_preserves_legitimate_historical_claude_proper_nouns():
    text = (
        'In the 18th century, artists carried a "Claude glass", a dark convex mirror, '
        "much like Claude Monet and Claude Shannon studied light and information. "
        "Meanwhile CLAUDE.md inside .claude/projects/demo mentions Opus 5.6."
    )
    clean = sanitize_text_for_blind_teacher(text)
    assert "Claude glass" in clean
    assert "Claude Monet" in clean
    assert "Claude Shannon" in clean
    assert "AGENTS.md" in clean
    assert find_blindness_leaks(clean) == []


def test_firewall_blocks_any_surviving_identity_or_distillation_meta_leak():
    for bad in [
        "This session came from Claude Code.",
        "Expand the summarized thinking from Anthropic.",
        "We are building a fine-tuning dataset for a student model.",
        "Check D:/repo/MinosFT/scripts.",
        "Model Opus 5.6 made this call.",
    ]:
        with pytest.raises(BlindnessViolationError):
            assert_teacher_blind({"prompt": bad})


def test_stage1_prompt_passes_blindness_firewall_and_uses_first_person_roleplay():
    sys_p, usr_p = build_stage1_messages(
        sanitized_history_text="[Step 0 | USER]\nFix the broken parser boundary check.",
        sanitized_action_text="Tool Calls:\nRead(parser.py)",
        sanitized_decision_notes="Need to inspect parser.py first to verify off-by-one slice bounds.",
        source_lang="en",
        has_images=False,
    )
    assert "first-person" in sys_p.lower()
    assert find_blindness_leaks({"system": sys_p, "user": usr_p}) == []
    assert "summarized thinking" not in sys_p.lower()
    assert "claude" not in (sys_p + usr_p).lower()


def test_opencode_cli_client_builds_sandboxed_minimal_command(tmp_path: Path):
    img = tmp_path / "shot.png"
    img.write_bytes(b"\x89PNG")
    cli = OpenCodeCLIClient(model="opencode-go/deepseek-v4.1-flash")
    cmd = cli.build_command(work_dir=tmp_path, images=[img])
    assert "run" in cmd
    assert "--pure" in cmd
    assert "-m" in cmd and cmd[cmd.index("-m") + 1] == "opencode-go/deepseek-v4.1-flash"
    assert "--format" in cmd and cmd[cmd.index("--format") + 1] == "json"
    assert "--thinking" in cmd
    assert "--dir" in cmd and cmd[cmd.index("--dir") + 1] == str(tmp_path)
    assert "-f" in cmd and cmd[cmd.index("-f") + 1] == str(img.resolve())


def test_claude_cli_blind_client_enforces_layer1_isolation_flags():
    cli = ClaudeCLIBlindClient(model="opus", effort="high")
    cmd = cli.build_command(system_prompt=STAGE1_SYSTEM_PROMPT, json_schema={"type": "object"}, has_images=True)
    assert "--print" in cmd
    assert "--safe-mode" in cmd
    assert "--restricted" in cmd
    assert "--tools" in cmd and cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd
    assert "--mcp-config" in cmd and cmd[cmd.index("--mcp-config") + 1] == '{"mcpServers":{}}'
    assert "--no-chrome" in cmd
    assert "--disable-slash-commands" in cmd
    assert "--no-session-persistence" in cmd
    assert "--permission-prompts" in cmd and cmd[cmd.index("--permission-prompts") + 1] == "none"
    assert "--system-prompt-snapshot" in cmd and cmd[cmd.index("--system-prompt-snapshot") + 1] == "off"
    assert "--add-dir" not in cmd
    assert "--system-prompt" in cmd
    assert "--input-format" in cmd and "stream-json" in cmd
    assert "--output-format" in cmd


def test_guardrail_refusal_falls_back_to_natural_dev_qa_and_deepseek_style_norm(tmp_path: Path):
    assert is_guardrail_refusal("I cannot impersonate another agent or adopt that persona.")
    assert is_guardrail_refusal("Safe fallback text", stop_reason="refusal")
    assert not is_guardrail_refusal('{"reasoning": "Inspect parser first.", "key_points": ["Inspect parser"]}')

    # Ensure Dev Q&A fallback prompt itself is strictly blind and natural (no prompt injection)
    qa_sys, qa_usr = build_stage1_dev_qa_messages(
        "[Step 0 | USER]\nFix the broken parser.",
        "Tool Calls:\nRead(parser.py)",
        "Inspect parser.py to check EOF loop bounds.",
        source_lang="en",
    )
    assert find_blindness_leaks({"s": qa_sys, "u": qa_usr}) == []
    assert "developer reviewing this step" in qa_usr.lower()

    # Build a 1-turn session and trigger a guardrail refusal on Mode 1A -> automatic Mode 1B + Stage 1.5
    inp = tmp_path / "sess.jsonl"
    rec = {
        "metadata": {"source": "claude", "model": "claude-opus-5-6", "model_weight": 3.0},
        "messages": [
            {"role": "user", "content": "Fix parser EOF handling."},
            {
                "role": "assistant",
                "reasoning_content": "Need to inspect parser.py before editing.",
                "content": "",
                "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "Read", "arguments": '{"path":"parser.py"}'}}],
            },
        ],
    }
    inp.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    queue, _ = extract_queue(input_jsonl=inp, scope="all", v4_dir=None, train_only=False)

    t_calls = {"n": 0}

    def teacher_handler(call: dict[str, Any]) -> ProviderResponse:
        t_calls["n"] += 1
        assert find_blindness_leaks({"s": call["system_prompt"], "u": call["user_prompt"]}) == []
        if t_calls["n"] == 1:
            # Mode 1A roleplay hits a guardrail refusal
            return ProviderResponse(
                text="I cannot impersonate an agent or pretend to be inside that session.",
                stop_reason="refusal",
                provider_name="mock-teacher",
            )
        # Mode 1B natural Dev Q&A succeeds cleanly
        assert "developer reviewing this step" in call["user_prompt"].lower()
        return ProviderResponse(
            text=json.dumps(
                {
                    "reasoning": (
                        "The developer's action reads parser.py first because the failure occurs at EOF "
                        "and inspecting the existing loop avoids breaking quoted multiline fields."
                    ),
                    "key_points": [
                        "Read parser.py before modifying code",
                        "Inspect EOF loop bounds to avoid breaking quoted multiline fields",
                    ],
                }
            ),
            provider_name="mock-teacher",
        )

    norm_seen = {"called": False}

    def judge_handler(call: dict[str, Any]) -> str:
        if "Reference First-Person Reasoning Style Examples" in call["user_prompt"]:
            norm_seen["called"] = True
            return json.dumps(
                {
                    "reasoning": (
                        "The failure happens right at EOF, so I need to inspect parser.py before making edits "
                        "to verify the loop bounds and ensure I do not break quoted multiline fields."
                    ),
                    "key_points": [
                        "Read parser.py before modifying code",
                        "Inspect EOF loop bounds to avoid breaking quoted multiline fields",
                    ],
                }
            )
        return json.dumps(
            {
                "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
                "total": 10,
                "missing_points": [],
                "invented_premise": False,
                "hindsight_leak": False,
                "action_mismatch": False,
                "feedback": "",
            }
        )

    def base_handler(_call: dict[str, Any]) -> str:
        return (
            "Before editing anything, I will read parser.py directly to check the EOF loop termination "
            "condition and confirm how quoted multiline fields are handled so the patch stays safe."
        )

    out_dir = tmp_path / "out"
    summary = run_pipeline(
        input_jsonl=inp,
        queue=queue,
        out_dir=out_dir,
        teacher_provider=MockProvider("mock-teacher", teacher_handler),
        base_provider=MockProvider("mock-base", base_handler),
        judge_provider=MockProvider("mock-judge", judge_handler),
        config=PipelineConfig(calibration_rate=0.0),
    )
    assert t_calls["n"] == 2
    assert norm_seen["called"]
    assert summary["accepted"] == 1
    assert summary["stage1_modes"] == {"dev_qa_natural_deepseek_normalized": 1}
    s1_row = json.loads((out_dir / "stage1.jsonl").read_text(encoding="utf-8").strip())
    assert s1_row["guardrail_fallback"] is True
    assert s1_row["stage1_mode"] == "dev_qa_natural_deepseek_normalized"


def test_sanitize_obj_drops_model_and_source_metadata_keys():
    san = sanitize_obj_for_blind_teacher(
        {"model": "claude-opus-5-6", "source": "claude", "path": ".claude/projects/foo", "args": {"file": "CLAUDE.md"}}
    )
    assert "model" not in san
    assert "source" not in san
    assert san["args"]["file"] == "AGENTS.md"
    assert find_blindness_leaks(san) == []


# ---------------------------------------------------------------------------
# 2. Tier 1 Deterministic Gates & Script Detection Tests
# ---------------------------------------------------------------------------


def test_tier1_allows_valuable_longer_extension_without_upper_cap():
    stage1 = (
        "The parser drops the last record when EOF has no trailing newline, so I should inspect parser.py "
        "before editing to verify the loop termination condition."
    )
    # 5x longer than Stage 1, every paragraph adds genuinely new engineering analysis (zero loops/code blocks)
    extended = (
        "Looking at the failure trace, the parser omits the final row whenever the input stream terminates "
        "without a trailing newline character. Opening parser.py first lets me verify whether the line iterator "
        "flushes its pending buffer at EOF or only upon encountering a delimiter.\n\n"
        "A second constraint worth verifying while reading is how quoted multi-line fields interact with the same "
        "EOF boundary. If the state machine flushes unconditionally on EOF, an unclosed quote might need a distinct "
        "syntax error rather than silent truncation.\n\n"
        "Third, I should confirm whether callers expect empty trailing lines to be skipped so my eventual patch "
        "does not turn a blank final line into a phantom empty record. Reading the exact loop structure keeps the "
        "upcoming fix minimal and safe."
    )
    res = run_tier1_gates(extended, stage1, expected_lang="en")
    assert res.passed, res.reasons


def test_tier1_catches_verbatim_copy_code_blocks_progress_lines_and_meta_leaks():
    stage1 = (
        "The parser drops the last row when EOF has no newline, so I will read parser.py first "
        "to confirm the exact slice condition before patching. After that I will run the focused "
        "parser tests, inspect any failure output, and only then adjust the loop boundary. The "
        "change must preserve the existing empty-input behavior and the trailing-delimiter path, "
        "so I will compare both fixtures before and after the edit and keep the fix narrowly scoped."
    )
    # Verbatim copy
    assert not run_tier1_gates(stage1, stage1).passed
    # Fenced code block
    with_code = stage1 + "\n\n```python\ndef fix(): pass\n```"
    r_code = run_tier1_gates(with_code, stage1)
    assert not r_code.passed and any("fenced_code_block" in r for r in r_code.reasons)
    # Progress line ending in period
    with_prog = (
        "I need to check the parser boundary carefully before patching.\n\n"
        "Still writing the layout stylesheet for the gallery section.\n\n"
        "Then I will verify the build."
    )
    r_prog = run_tier1_gates(with_prog, stage1)
    assert not r_prog.passed and any("summarizer_progress_line" in r for r in r_prog.reasons)
    # Meta leak
    with_meta = (
        "Based on the brief decision notes above, I should read parser.py to confirm the boundary condition "
        "and keep the change minimal."
    )
    r_meta = run_tier1_gates(with_meta, stage1)
    assert not r_meta.passed and any("meta_or_brand_leak" in r for r in r_meta.reasons)


def test_tier1_catches_voxel_brainstorming_list_enumeration_loop():
    loop_think = (
        "I need roughly 200,000 voxels total for the scene composition. Let me evaluate possible additions:\n"
        "- Add a row of lanterns along the west bridge? No.\n"
        "- Add a row of rocks beside the north pond? No.\n"
        "- Add a row of bamboo behind the east gate? No.\n"
        "- Add a row of pillars under the south eaves? No.\n"
        "I will proceed with adjusting the pagoda roof overhang instead."
    )
    is_loop, reason = detect_list_enumeration_loop(loop_think)
    assert is_loop
    assert "brainstorming_dismissal_loop" in reason
    res = run_tier1_gates(loop_think, "Need to adjust pagoda roof overhang to balance composition and voxel budget.")
    assert not res.passed


def test_script_detector_flags_non_en_but_allows_thai_on_thai_turns():
    # English turn with stray Chinese -> flagged
    d_zh = detect_unexpected_scripts("Check the layout spacing 这里有问题 before updating CSS.", expected_lang="en")
    assert d_zh.flagged and "han_cjk" in d_zh.scripts
    # English turn with Japanese (for ryokan page) -> flagged for context-aware self-review (NOT blind reject)
    d_jp = detect_unexpected_scripts("Keep the hero title 旅館・静寂 centered above the image.", expected_lang="en")
    assert d_jp.flagged and ("han_cjk" in d_jp.scripts or "kana_jp" in d_jp.scripts)
    # Thai turn with Thai text -> NOT flagged
    d_th = detect_unexpected_scripts("ต้องอ่านไฟล์ parser.py ก่อนแก้เพื่อดูเงื่อนไขขอบเขตของ loop", expected_lang="th")
    assert not d_th.flagged


def test_judge_normalizer_enforces_hard_gates():
    # Even if raw JSON claimed premise_coverage=3, non-empty missing_points MUST cap it to 2 and fail
    norm = normalize_judge_result(
        {
            "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
            "total": 10,
            "missing_points": ["Verify EOF quote handling"],
            "invented_premise": False,
            "hindsight_leak": False,
            "action_mismatch": False,
            "feedback": "Missing EOF quote point.",
        }
    )
    assert norm["scores"]["premise_coverage"] == 2
    assert norm["total"] == 9
    assert not norm["hard_gates_ok"]
    assert not norm["passed"]


# ---------------------------------------------------------------------------
# 3. End-to-End Autonomous Pipeline Integration Tests
# ---------------------------------------------------------------------------


def _sample_sessions(img_file: Path) -> list[dict[str, Any]]:
    return [
        {
            "metadata": {"source": "claude", "model": "claude-opus-5-6", "model_weight": 3.0},
            "messages": [
                {
                    "role": "user",
                    "content": "Build a serene Japanese ryokan landing page titled 旅館・静寂 in `<REPO>/Opus 5.6/Benchmark/ryokan`.",
                },
                {
                    "role": "assistant",
                    "reasoning_content": (
                        "I'm checking the workspace first to see if index.html exists before writing.\n\n"
                        "Still writing the initial plan...\n\n"
                        "Also checking CLAUDE.md and .claude/projects/demo."
                    ),
                    "content": "",
                    "tool_calls": [
                        {"id": "tc1", "type": "function", "function": {"name": "Read", "arguments": '{"path":"index.html"}'}}
                    ],
                },
                {
                    "role": "tool",
                    "tool_call_id": "tc1",
                    "content": "Captured current preview screenshot.",
                    "images": [{"path": img_file.name, "width": 64, "height": 64}],
                },
                {
                    "role": "assistant",
                    "reasoning_content": (
                        "I'm updating the stylesheet to preserve the Japanese heading 旅館・静寂 and fix hero alignment."
                    ),
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "tc2",
                            "type": "function",
                            "function": {"name": "Write", "arguments": json.dumps({"path": "styles.css", "content": "x" * 4500})},
                        }
                    ],
                },
            ],
        },
        # Opus 5.5 should be excluded automatically
        {
            "metadata": {"source": "claude", "model": "claude-opus-5-5", "model_weight": 2.0},
            "messages": [
                {"role": "user", "content": "Run pytest."},
                {"role": "assistant", "reasoning_content": "Run tests now.", "content": "", "tool_calls": []},
            ],
        },
    ]


def test_full_autonomous_pipeline_retry_dpo_lang_review_calibration_resume_and_apply(tmp_path: Path):
    img_dir = tmp_path / "images_v7"
    img_dir.mkdir()
    img_file = img_dir / "preview.png"
    # Minimal valid 1x1 PNG bytes
    img_file.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    )

    inp = tmp_path / "full_normalized_v7_translated.jsonl"
    sessions = _sample_sessions(img_file)
    inp.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in sessions) + "\n", encoding="utf-8")

    queue, stats = extract_queue(input_jsonl=inp, scope="all", v4_dir=None, train_only=False)
    assert stats["selected_turns"] == 2  # Opus 5.5 excluded!
    assert queue[1]["tier"] == "tier_a"  # large write >= 4000 chars

    # Pre-flight blindness verification must pass 100% with 0 leaks
    blind_res = verify_blindness_on_queue(input_jsonl=inp, queue=queue, images_dir=img_dir)
    assert blind_res["checked"] == 2 and blind_res["blocked"] == 0

    # Mock Teacher: verify every Stage 1 call is strictly blind + receives image on turn 2
    teacher_calls = {"stage1": 0, "calib": 0}

    def teacher_handler(call: dict[str, Any]) -> str:
        assert find_blindness_leaks({"s": call["system_prompt"], "u": call["user_prompt"]}) == []
        if "Candidate Internal Reasoning To Evaluate" in call["user_prompt"]:
            teacher_calls["calib"] += 1
            return json.dumps(
                {
                    "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
                    "total": 10,
                    "missing_points": [],
                    "invented_premise": False,
                    "hindsight_leak": False,
                    "action_mismatch": False,
                    "feedback": "",
                }
            )
        teacher_calls["stage1"] += 1
        if teacher_calls["stage1"] == 2:
            # Turn 2 MUST receive the real image from causal history
            assert len(call["images"]) == 1 and call["images"][0].name == "preview.png"
        return json.dumps(
            {
                "reasoning": (
                    "I need to inspect the existing project layout and configuration before authoring new markup "
                    "so I respect current structure and avoid overwriting working files."
                ),
                "key_points": [
                    "Inspect existing project layout before writing",
                    "Preserve intentional Japanese ryokan heading and clean typography",
                ],
            }
        )

    # Mock Base:
    # - Turn 1, attempt 1: accidentally leaks Chinese ("这里先检查") AND misses key point -> Judge rejects (DPO rejected)
    # - Turn 1, attempt 2: fixes leak and covers all points cleanly -> Judge scores 10 (DPO chosen + accepted!)
    # - Turn 2, attempt 1: intentionally uses Japanese heading "旅館・静寂" -> Self-Review preserves it -> Judge scores 9!
    base_state = {"calls": 0}

    def base_handler(call: dict[str, Any]) -> str:
        base_state["calls"] += 1
        if base_state["calls"] == 1:
            return (
                "Before touching any files, 这里先检查 I will inspect index.html to see what markup is already in place "
                "so I do not overwrite existing structure."
            )
        if base_state["calls"] == 2:
            # Retry received feedback
            assert "Revision Required" in call["user_prompt"]
            return (
                "First I will read index.html to verify the existing layout structure before editing, "
                "keeping the intended Japanese ryokan heading and typographic hierarchy intact."
            )
        # Turn 2: MUST see Turn 1's accepted rewrite in causal history (not old "Still writing"!)
        assert "Still writing" not in call["user_prompt"]
        assert "typographic hierarchy intact" in call["user_prompt"]
        assert len(call["images"]) == 1
        return (
            "Looking at the captured preview screenshot, the hero spacing around the Japanese title 旅館・静寂 "
            "needs balanced vertical margins and cleaner typographic scale, so I am writing styles.css to inspect "
            "the existing layout structure and refine the alignment cleanly."
        )

    # Mock Multimodal Judge (`deepseek-v4.1-flash`) + Context-Aware Language Self-Review
    judge_state = {"evals": 0, "lang_reviews": 0}

    def judge_handler(call: dict[str, Any]) -> str:
        u = call["user_prompt"]
        if "Detected Unexpected Scripts" in u:
            judge_state["lang_reviews"] += 1
            if "这里先检查" in u:
                # Accidental Chinese leak -> revise out!
                return json.dumps(
                    {
                        "intentional": False,
                        "reason": "Stray Chinese phrase inside English reasoning.",
                        "revised_text": (
                            "Before touching any files, I will inspect index.html to see what markup is already in place "
                            "so I do not overwrite existing structure."
                        ),
                    }
                )
            if "旅館・静寂" in u:
                # Intentional Japanese ryokan title -> preserve!
                return json.dumps(
                    {
                        "intentional": True,
                        "reason": "Task explicitly asks for Japanese ryokan title 旅館・静寂.",
                        "revised_text": "",
                    }
                )
        judge_state["evals"] += 1
        if judge_state["evals"] == 1:
            return json.dumps(
                {
                    "scores": {"premise_coverage": 2, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 1},
                    "total": 8,
                    "missing_points": ["Preserve intentional Japanese ryokan heading and clean typography"],
                    "invented_premise": False,
                    "hindsight_leak": False,
                    "action_mismatch": False,
                    "feedback": "Add explicit note about preserving the Japanese ryokan heading and typography.",
                }
            )
        if judge_state["evals"] == 3:
            # Turn 2 Judge MUST also receive the actual image!
            assert len(call["images"]) == 1 and call["images"][0].name == "preview.png"
        return json.dumps(
            {
                "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
                "total": 10,
                "missing_points": [],
                "invented_premise": False,
                "hindsight_leak": False,
                "action_mismatch": False,
                "feedback": "",
            }
        )

    out_dir = tmp_path / "run_out"
    teacher = MockProvider("mock-teacher", teacher_handler)
    base = MockProvider("mock-base", base_handler)
    judge = MockProvider("mock-judge", judge_handler)

    cfg = PipelineConfig(mode="standard", max_retries=3, calibration_rate=1.0, images_dir=img_dir)
    summary = run_pipeline(
        input_jsonl=inp,
        queue=queue,
        out_dir=out_dir,
        teacher_provider=teacher,
        base_provider=base,
        judge_provider=judge,
        calibration_provider=teacher,
        config=cfg,
    )

    assert summary["accepted"] == 2
    assert summary["fallback"] == 0
    assert summary["blindness_blocked"] == 0
    assert summary["dpo_pairs"] == 1  # Turn 1 failed attempt 1 -> passed attempt 2 at score 10!
    assert summary["language_self_reviews"]["total_flagged"] == 2
    assert summary["language_self_reviews"]["revised_leaks"] == 1
    assert summary["language_self_reviews"]["preserved_intentional"] == 1
    assert summary["teacher_calibration"]["audited"] == 2
    assert teacher_calls["calib"] == 2

    # Check Turn 2 preserved intentional Japanese title in accepted.jsonl
    accepted_rows = [json.loads(l) for l in (out_dir / "accepted.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert "旅館・静寂" in accepted_rows[1]["final_think"]
    assert "这里先检查" not in accepted_rows[0]["final_think"]

    # Crash-safe resume: re-running on the same out_dir should do ZERO new provider calls!
    prev_base_calls = base_state["calls"]
    summary2 = run_pipeline(
        input_jsonl=inp,
        queue=queue,
        out_dir=out_dir,
        teacher_provider=teacher,
        base_provider=base,
        judge_provider=judge,
        calibration_provider=teacher,
        config=cfg,
    )
    assert base_state["calls"] == prev_base_calls
    assert summary2["accepted"] == 2

    # Lossless apply: only reasoning_content changes; tool_calls and Opus 5.5 stay untouched
    out_norm = tmp_path / "full_normalized_v8_guided.jsonl"
    app_stats = apply_accepted_rewrites(input_jsonl=inp, accepted_jsonl=out_dir / "accepted.jsonl", output_jsonl=out_norm)
    assert app_stats == {"sessions_total": 2, "sessions_modified": 1, "turns_replaced": 2, "turns_backfilled": 0,
                         "rewrites_naming_sanitised_names": 0, "rewrites_unapplied": 0, "rewrites_applied_twice": 0,
                         "legacy_matches": 0}
    rebuilt = [json.loads(l) for l in out_norm.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert rebuilt[0]["messages"][0] == sessions[0]["messages"][0]
    assert rebuilt[0]["messages"][1]["tool_calls"] == sessions[0]["messages"][1]["tool_calls"]
    assert rebuilt[0]["messages"][1]["reasoning_content"] == accepted_rows[0]["final_think"]
    assert rebuilt[0]["messages"][3]["reasoning_content"] == accepted_rows[1]["final_think"]
    assert rebuilt[1] == sessions[1]


def test_parallel_batch_stage1_and_stage2_batch_export(tmp_path: Path):
    img_dir = tmp_path / "images_v7"
    img_dir.mkdir()
    img_file = img_dir / "preview.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    inp = tmp_path / "sess.jsonl"
    sessions = _sample_sessions(img_file)
    inp.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in sessions) + "\n", encoding="utf-8")

    queue, _ = extract_queue(input_jsonl=inp, scope="all", v4_dir=None, train_only=False)
    out_dir = tmp_path / "batch_out"
    out_dir.mkdir()
    q_path = out_dir / "queue.jsonl"
    q_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in queue) + "\n", encoding="utf-8")

    def t_handler(_call: dict[str, Any]) -> str:
        return json.dumps(
            {
                "reasoning": "Inspect the existing layout directly before editing so we preserve intentional design choices.",
                "key_points": ["Inspect existing layout before editing"],
            }
        )

    def j_handler(_call: dict[str, Any]) -> str:
        return json.dumps({"intentional": True, "reason": "ok", "revised_text": ""})

    summary = run_pipeline(
        input_jsonl=inp,
        queue=queue,
        out_dir=out_dir,
        teacher_provider=MockProvider("mock-t", t_handler),
        base_provider=MockProvider("mock-b", lambda _: ""),
        judge_provider=MockProvider("mock-j", j_handler),
        config=PipelineConfig(stage1_only=True, workers=2, images_dir=img_dir),
    )
    assert summary["stage1_completed"] == 2
    assert summary["stage1_errors"] == 0

    exp_jsonl = out_dir / "stage2_batch_input.jsonl"
    img_manifest = out_dir / "stage2_images_manifest.txt"
    exp = export_stage2_batch(
        input_jsonl=inp,
        queue_jsonl=q_path,
        stage1_jsonl=out_dir / "stage1.jsonl",
        output_jsonl=exp_jsonl,
        images_dir=img_dir,
        images_manifest_path=img_manifest,
    )
    assert exp["exported_turns"] == 2
    assert exp["unique_images"] == 1
    assert img_manifest.read_text(encoding="utf-8").strip() == "preview.png"
    rows = [json.loads(l) for l in exp_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 2
    assert rows[1]["images"] == ["preview.png"]
    assert find_blindness_leaks(rows) == []
    # The action kind reaches the Stage 2 prompt so routine steps get their efficiency budget.
    assert all("Efficiency target:" in row["user_prompt"] for row in rows)


def test_aimd_concurrency_controller_and_end_of_batch_timeout_recovery(tmp_path: Path):
    # 1. AIMD controller halves active slots on timeout and ramps back up after clean streak
    ctl = AdaptiveConcurrencyController(max_limit=16, min_limit=2, ramp_every=3, cooldown_range=(0.0, 0.0))
    assert ctl.current_limit == 16
    ctl.on_throttle("timeout_240s")
    assert ctl.current_limit == 8
    # Debounce within 3s prevents 16 concurrent threads from collapsing instantly
    ctl.on_throttle("timeout_240s")
    assert ctl.current_limit == 8
    for _ in range(3):
        ctl.on_success()
    assert ctl.current_limit == 9

    # 2. End-of-batch error-recovery pass automatically recovers turns that timed out under high load
    img_dir = tmp_path / "images_v7"
    img_dir.mkdir()
    img_file = img_dir / "preview.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    inp = tmp_path / "sess.jsonl"
    sessions = _sample_sessions(img_file)
    inp.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in sessions) + "\n", encoding="utf-8")
    queue, _ = extract_queue(input_jsonl=inp, scope="all", v4_dir=None, train_only=False)
    out_dir = tmp_path / "recover_out"
    out_dir.mkdir()

    seen_attempts: dict[str, int] = {}

    def flaky_teacher(call: dict[str, Any]) -> str:
        # Fail first attempt on every turn with a simulated concurrency timeout, succeed on recovery pass!
        key = call["user_prompt"][:120]
        seen_attempts[key] = seen_attempts.get(key, 0) + 1
        if seen_attempts[key] == 1:
            raise TimeoutError("OpenCodeCLIClient timed out after 240s")
        return json.dumps(
            {
                "reasoning": "Inspect the existing project layout before editing so we avoid clobbering working files.",
                "key_points": ["Inspect existing project layout before editing"],
            }
        )

    summary = run_pipeline(
        input_jsonl=inp,
        queue=queue,
        out_dir=out_dir,
        teacher_provider=MockProvider("flaky-t", flaky_teacher),
        base_provider=MockProvider("mock-b", lambda _: ""),
        judge_provider=MockProvider("mock-j", lambda _: json.dumps({"intentional": True, "reason": "ok", "revised_text": ""})),
        config=PipelineConfig(stage1_only=True, workers=2, error_retry_passes=1, images_dir=img_dir),
    )
    assert summary["stage1_completed"] == 2
    assert summary["stage1_errors"] == 0
    assert not (out_dir / "stage1_errors.jsonl").exists()


def test_clean_stage1_residual_leaks_and_verify_stage2_batch_retry_dpo(tmp_path: Path):
    img_dir = tmp_path / "images_v7"
    img_dir.mkdir()
    img_file = img_dir / "preview.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    inp = tmp_path / "sess.jsonl"
    sessions = _sample_sessions(img_file)
    inp.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in sessions) + "\n", encoding="utf-8")
    queue, _ = extract_queue(input_jsonl=inp, scope="all", v4_dir=None, train_only=False)
    out_dir = tmp_path / "async_out"
    out_dir.mkdir()
    q_path = out_dir / "queue.jsonl"
    q_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in queue) + "\n", encoding="utf-8")

    # Seed stage1.jsonl where Turn 1 has a stray Persian leak ("دریافت") and Turn 2 is clean
    s1_path = out_dir / "stage1.jsonl"
    s1_rows = [
        {
            "turn_key": queue[0]["turn_key"],
            "session_id": queue[0]["session_id"],
            "msg_index": queue[0]["msg_index"],
            "reasoning": "Inspect index.html first so we دریافت preserve the existing structure before editing.",
            "key_points": ["Inspect index.html first", "Preserve existing structure"],
        },
        {
            "turn_key": queue[1]["turn_key"],
            "session_id": queue[1]["session_id"],
            "msg_index": queue[1]["msg_index"],
            "reasoning": "The hero preview shows uneven spacing around the title, so I will write styles.css next.",
            "key_points": ["Fix uneven hero spacing in styles.css"],
        },
    ]
    s1_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in s1_rows) + "\n", encoding="utf-8")

    def judge_handler(call: dict[str, Any]) -> str:
        u = call["user_prompt"]
        if "Detected Unexpected Scripts" in u:
            return json.dumps(
                {
                    "intentional": False,
                    "reason": "Stray Persian token in English reasoning.",
                    "revised_text": "Inspect index.html first so we preserve the existing structure before editing.",
                }
            )
        return json.dumps(
            {
                "scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2},
                "total": 10,
                "missing_points": [],
                "invented_premise": False,
                "hindsight_leak": False,
                "action_mismatch": False,
                "feedback": "",
            }
        )

    judge = MockProvider("mock-judge", judge_handler)
    clean_stats = clean_stage1_residual_leaks(
        input_jsonl=inp,
        queue_jsonl=q_path,
        stage1_jsonl=s1_path,
        judge_provider=judge,
        workers=2,
    )
    assert clean_stats["flagged_before"] == 1
    assert clean_stats["revised"] == 1
    assert clean_stats["remaining_leaks"] == 0
    assert (out_dir / "stage1.jsonl.bak").exists()

    # Stage 2 Attempt 1 from Colab: Turn 1 hits a v4 brainstorming loop (fails Tier 1!), Turn 2 passes cleanly!
    s2_out_1 = out_dir / "stage2_outputs_att1.jsonl"
    s2_out_1.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "turn_key": queue[0]["turn_key"],
                        "attempt": 1,
                        "base_think": (
                            "Let me brainstorm what to inspect:\n"
                            "- Add a check on file A? No.\n"
                            "- Add a check on file B? No.\n"
                            "- Add a check on file C? No.\n"
                            "Inspect index.html."
                        ),
                    }
                ),
                json.dumps(
                    {
                        "turn_key": queue[1]["turn_key"],
                        "attempt": 1,
                        "base_think": (
                            "Looking directly at the preview screenshot, vertical margins around the hero heading "
                            "are imbalanced, so I will write the updated styles.css to tighten spacing cleanly."
                        ),
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    sum1 = verify_stage2_batch(
        input_jsonl=inp,
        out_dir=out_dir,
        stage2_outputs_jsonl=s2_out_1,
        judge_provider=judge,
        config=PipelineConfig(workers=2, max_retries=3, images_dir=img_dir),
    )
    assert sum1["accepted"] == 1
    assert sum1["stage3_batch_run"]["queued_for_retry"] == 1
    retry_batch_path = out_dir / "stage2_retry_batch_input.jsonl"
    assert retry_batch_path.exists()
    retry_rows = [json.loads(l) for l in retry_batch_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(retry_rows) == 1 and retry_rows[0]["attempt"] == 2
    assert "brainstorming_dismissal_loop" in retry_rows[0]["user_prompt"]

    # Stage 2 Attempt 2 retry succeeds -> accepted + harvests DPO pair (chosen 10 vs rejected v4 loop!)
    s2_out_2 = out_dir / "stage2_outputs_att2.jsonl"
    s2_out_2.write_text(
        json.dumps(
            {
                "turn_key": queue[0]["turn_key"],
                "attempt": 2,
                "base_think": (
                    "Before editing anything, I will read index.html directly to verify the current DOM "
                    "structure and make sure no existing layout pieces are overwritten."
                ),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    sum2 = verify_stage2_batch(
        input_jsonl=inp,
        out_dir=out_dir,
        stage2_outputs_jsonl=s2_out_2,
        judge_provider=judge,
        config=PipelineConfig(workers=2, max_retries=3, images_dir=img_dir),
    )
    assert sum2["accepted"] == 2
    assert sum2["dpo_pairs"] == 1
    assert not retry_batch_path.exists()


def test_colab_stage2_batch_helpers_and_dry_run(tmp_path: Path):
    assert colab_s2.clean_generated_thinking("<think>\nClean direct reasoning.\n</think>") == "Clean direct reasoning."
    assert (
        colab_s2.clean_generated_thinking("draft\n</think>\n" + "A" * 100)
        == "A" * 100
    )

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    (img_dir / "a.png").write_bytes(b"\x89PNG")
    row = {
        "turn_key": "s1::m1::abc",
        "system_prompt": "sys",
        "user_prompt": "usr",
        "images": ["a.png", "missing.png"],
    }
    msgs, imgs = colab_s2.build_vl_messages(row, img_dir)
    assert len(imgs) == 1 and imgs[0].name == "a.png"
    assert isinstance(msgs[1]["content"], list) and msgs[1]["content"][0] == {"type": "image"}

    in_p = tmp_path / "in.jsonl"
    out_p = tmp_path / "out.jsonl"
    in_p.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert colab_s2.main(["--input", str(in_p), "--output", str(out_p), "--dry-run"]) == 0


def test_v51_opus55_long_horizon_extract_backfill_merge_and_apply(tmp_path: Path):
    """End-to-end verification of v5.1 cluster-aware Opus 5.5 backfill + Stage 2 merge + lossless apply."""
    from scripts.v5_distill.pipeline import merge_stage2_batches
    from scripts.v5_distill.prompts import build_judge_messages, build_stage1_star_backfill_messages

    # Session 1: rich Opus 5.5 coding session with 0 thinking, Thai prompt, English tool turns,
    # 1 Thai visible prose turn (must be skipped!), and 1 polling Bash turn (must be skipped!)
    s_good = {
        "metadata": {"source": "claude", "model": "claude-opus-5-5"},
        "messages": [
            {"role": "user", "content": "ช่วยแก้ bug parser.py ที่ crash ตอน EOF ในโปรเจกต์ web-app หน่อย"},
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "Checking parser.py around EOF handling first.",
                "tool_calls": [{"function": {"name": "Read", "arguments": {"file_path": "src/parser.py"}}}],
            },
            {"role": "tool", "content": "10: def parse(buf):\n11:     return buf[i+1]  # IndexError on EOF"},
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "Edit",
                            "arguments": {"file_path": "src/parser.py", "old_string": "buf[i+1]", "new_string": "buf[i]"},
                        }
                    }
                ],
            },
            {"role": "tool", "content": "Edited src/parser.py"},
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "",
                "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "pytest tests/test_parser.py"}}}],
            },
            {"role": "tool", "content": "Traceback (most recent call last):\nAssertionError: trailing newline"},
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "Edit",
                            "arguments": {
                                "file_path": "src/parser.py",
                                "old_string": "buf[i]",
                                "new_string": "buf[i].rstrip('\\n')",
                            },
                        }
                    }
                ],
            },
            {"role": "tool", "content": "Edited src/parser.py"},
            # Polling turn (must be excluded)
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "",
                "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "sleep 5"}}}],
            },
            {"role": "tool", "content": ""},
            # Thai visible prose turn (must be excluded because 03 drops Opus 5.5 Thai prose!)
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "แก้เสร็จแล้วครับ เดี๋ยวรันเทสต์อีกรอบ",
                "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "pytest"}}}],
            },
            {"role": "tool", "content": "2 passed"},
            # Cleanly finished via SubagentHandback
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "",
                "tool_calls": [{"function": {"name": "SubagentHandback", "arguments": {"summary": "Fixed parser EOF bug."}}}],
            },
        ],
    }
    # Session 2: zero-Edit bash-only Opus 5.5 session (must be excluded completely!)
    s_bash_only = {
        "metadata": {"source": "claude", "model": "claude-opus-5-5"},
        "messages": [
            {"role": "user", "content": "Check disk usage and git status"},
            {
                "role": "assistant",
                "reasoning_content": "",
                "content": "",
                "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "git status"}}}],
            },
            {"role": "tool", "content": "clean"},
        ],
    }

    inp = tmp_path / "norm.jsonl"
    inp.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in (s_good, s_bash_only)) + "\n", encoding="utf-8")

    queue, stats = extract_queue(input_jsonl=inp, scope="opus55_long_horizon", v4_dir=None, train_only=False)
    assert stats["selected_sessions"] == 1
    # Whole-session backfill: Read, Edit, Bash(pytest), Edit(recovery) -> 0 empty prefix gaps! sleep, Thai prose, SubagentHandback excluded!
    assert stats["selected_turns"] == 4
    assert stats["edit_turns"] == 2
    assert stats["recovery_turns"] == 1
    assert stats["thai_turns"] == 0
    assert all(q["backfill_mode"] == "star_action_grounded" for q in queue)
    assert all(q["source_lang"] == "en" for q in queue)

    # Blindness verification must pass 100% on star_action_grounded prompt
    blind = verify_blindness_on_queue(input_jsonl=inp, queue=queue)
    assert blind["checked"] == 4 and blind["blocked"] == 0

    # Prompt sanity checks
    sys1, usr1 = build_stage1_star_backfill_messages("hist", "Edit(parser.py)", source_lang="en", action_kind="edit_write")
    assert "ANTI-HINDSIGHT / STRICT CAUSAL GROUNDING" in sys1 and "Brief Decision Notes" not in usr1
    assert "CODE EDIT/WRITE" in usr1
    _, j_usr = build_judge_messages("hist", "Edit(parser.py)", "ref", ["p1"], "cand", "en", star_backfill=True)
    assert "STRICT CAUSAL GROUNDING GATE" in j_usr

    # Stage 1A (Strict Causal default: star_lookahead=False!) + 0ms Symbol Gate + Stage 1B 3-Rule Auditor
    out_v51 = tmp_path / "v51"
    out_v51.mkdir(parents=True, exist_ok=True)
    (out_v51 / "queue.jsonl").write_text("\n".join(json.dumps(q, ensure_ascii=False) for q in queue) + "\n", encoding="utf-8")

    s1a_saw_lookahead = {"count": 0}
    s1b_audit_calls = {"count": 0}
    s1b_saw_unseen_alert = {"count": 0}

    def _s1_teacher_fn(call: dict[str, Any]) -> str:
        if "Privileged Future Trajectory" in call["user_prompt"]:
            s1a_saw_lookahead["count"] += 1
        # Simulate a magic-symbol / unread-line leak on the Read turn (before reading parser.py!)
        if "ROUTINE INSPECTION" in call["user_prompt"]:
            return json.dumps(
                {
                    "reasoning": "Line 11 of src/parser.py calls `validateSession` causing an IndexError, so I will read it first.",
                    "key_points": ["Line 11 calls validateSession", "Inspect src/parser.py"],
                }
            )
        return json.dumps(
            {
                "reasoning": "The traceback shows an IndexError at EOF in src/parser.py, so I will patch the index bound directly.",
                "key_points": ["Traceback shows IndexError at EOF in src/parser.py", "Patch index bound directly"],
            }
        )

    def _s1b_auditor_fn(call: dict[str, Any]) -> str:
        u = call["user_prompt"]
        if "Detected Unexpected Scripts" in u:
            return json.dumps({"intentional": True, "reason": "ok", "revised_text": ""})
        if "3-Rule Causal Check" in u:
            s1b_audit_calls["count"] += 1
            # CRITICAL INVARIANT: Stage 1B auditor MUST NEVER see future lookahead!
            assert "Privileged Future Trajectory" not in u
            assert "[Final Assistant Reply To User" not in u
            if "Deterministic 0ms Scanner Alert" in u:
                s1b_saw_unseen_alert["count"] += 1
                assert "validateSession" in u and "line 11" in u
                return json.dumps(
                    {
                        "hindsight_leak": True,
                        "calibration_fail": False,
                        "action_echo": False,
                        "leaked_claims": ["Cited unread line 11 and unseen symbol validateSession before reading src/parser.py"],
                        "revised_reasoning": "The user reported an EOF crash in src/parser.py, so I will read parser.py first to inspect the boundary logic.",
                        "revised_key_points": ["User reported EOF crash in src/parser.py", "Read parser.py to inspect boundary logic"],
                    }
                )
            return json.dumps(
                {
                    "hindsight_leak": False,
                    "calibration_fail": False,
                    "action_echo": False,
                    "leaked_claims": [],
                    "revised_reasoning": "",
                    "revised_key_points": ["ok"],
                }
            )
        raise AssertionError(f"Unexpected auditor prompt: {u[:120]}")

    s1_teacher = MockProvider("mock-s1", _s1_teacher_fn)
    mock_judge = MockProvider("mock-j", _s1b_auditor_fn)
    s1_summary = run_pipeline(
        input_jsonl=inp,
        queue=queue,
        out_dir=out_v51,
        teacher_provider=s1_teacher,
        base_provider=MockProvider("mock-b", lambda _c: ""),
        judge_provider=mock_judge,
        config=PipelineConfig(stage1_only=True, workers=2),  # star_lookahead defaults to False!
    )
    assert s1a_saw_lookahead["count"] == 0  # Strict Causal default!
    assert s1b_audit_calls["count"] == 4
    assert s1b_saw_unseen_alert["count"] == 1
    assert s1_summary["stage1_hindsight_audit"]["audited"] == 4
    assert s1_summary["stage1_hindsight_audit"]["leaks_caught"] == 1
    assert s1_summary["stage1_hindsight_audit"]["unseen_symbol_flags_before"] == 1
    assert s1_summary["stage1_hindsight_audit"]["unseen_symbol_flags_after"] == 0
    assert s1_summary["stage1_hindsight_audit"]["leaks_revised"] == 1
    s1_rows = [json.loads(l) for l in (out_v51 / "stage1.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    read_row = next(r for r in s1_rows if r["msg_index"] == 1)
    assert "validateSession" not in read_row["reasoning"] and "Line 11" not in read_row["reasoning"]
    assert "raw_stage1a_reasoning" in read_row and "validateSession" in read_row["raw_stage1a_reasoning"]
    exp_v51 = export_stage2_batch(
        input_jsonl=inp,
        queue_jsonl=out_v51 / "queue.jsonl",
        stage1_jsonl=out_v51 / "stage1.jsonl",
        output_jsonl=out_v51 / "stage2_batch_input.jsonl",
    )
    assert exp_v51["exported_turns"] == 4

    # Simulate merging with an existing v5 batch file
    v5_batch = tmp_path / "v5_stage2.jsonl"
    v5_batch.write_text(
        json.dumps(
            {
                "turn_key": "v5sess::m1::aaaa",
                "session_id": "v5sess",
                "msg_index": 1,
                "source_lang": "en",
                "source_batch": "v5_guided",
                "system_prompt": "s",
                "user_prompt": "u",
                "images": ["shot1.png"],
                "stage1_chars": 100,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    merged_out = tmp_path / "merged_stage2.jsonl"
    merged_manifest = tmp_path / "merged_imgs.txt"
    m_stats = merge_stage2_batches(
        batch_inputs=[v5_batch, out_v51 / "stage2_batch_input.jsonl"],
        output_jsonl=merged_out,
        images_manifest_path=merged_manifest,
    )
    assert m_stats["merged_turns"] == 5
    assert m_stats["by_source_batch"] == {"v5_guided": 1, "v5_1_star_backfill": 4}
    assert m_stats["unique_images"] == 1

    # Lossless apply MUST populate previously empty reasoning_content on Opus 5.5 turns!
    acc_v51 = out_v51 / "accepted.jsonl"
    acc_v51.write_text(
        json.dumps(
            {
                "turn_key": queue[1]["turn_key"],
                "session_id": queue[1]["session_id"],
                "msg_index": queue[1]["msg_index"],
                "final_think": "Backfilled causal engineering thought for EOF Edit.",
                "score": 9,
                "sft_weight": 0.7,
                "source": "v5_1_star_backfill",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    out_norm = tmp_path / "norm_applied.jsonl"
    app = apply_accepted_rewrites(input_jsonl=inp, accepted_jsonl=[acc_v51], output_jsonl=out_norm)
    assert app["turns_replaced"] == 1 and app["turns_backfilled"] == 1
    rebuilt = [json.loads(l) for l in out_norm.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert rebuilt[0]["messages"][queue[1]["msg_index"]]["reasoning_content"] == "Backfilled causal engineering thought for EOF Edit."
    assert rebuilt[1] == s_bash_only


def test_target_file_read_pinning_and_lookahead_task_boundary():
    """Verify Edit turns pin earlier Read output of the same file AND lookahead stops at next user task."""
    from scripts.v5_distill.extractor import build_causal_turn_context, build_future_lookahead_context

    msgs = [
        {"role": "user", "content": "Fix kernel_math.cu index overflow bug"},
        {"role": "assistant", "tool_calls": [{"function": {"name": "Read", "arguments": {"file_path": "src/kernel_math.cu"}}}]},
        {"role": "tool", "content": "PINNED_TARGET_CODE: int idx = blockIdx.x * blockDim.x + threadIdx.x;"},
        {"role": "assistant", "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "git status"}}}]},
        {"role": "tool", "content": "clean status"},
        {"role": "assistant", "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "ls tests"}}}]},
        {"role": "tool", "content": "test_a.py"},
        {"role": "assistant", "tool_calls": [{"function": {"name": "Bash", "arguments": {"command": "pytest"}}}]},
        {"role": "tool", "content": "FAILED test_overflow"},
        # msg_index = 9: Edit src/kernel_math.cu (4 tool calls after Read, so keep_results=2 would drop Read unless pinned!)
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "function": {
                        "name": "Edit",
                        "arguments": {"file_path": "src/kernel_math.cu", "old_string": "int idx", "new_string": "int64_t idx"},
                    }
                }
            ],
        },
        {"role": "tool", "content": "Edited src/kernel_math.cu"},
        {"role": "assistant", "content": "Fixed int32 overflow in src/kernel_math.cu by promoting idx to int64_t."},
        # Next substantive user task (MUST NOT appear in lookahead!)
        {"role": "user", "content": "Now please build a completely separate README documentation site."},
        {"role": "assistant", "content": "UNRELATED_TASK_TWO_REPLY"},
    ]

    ctx = build_causal_turn_context(msgs, 9, keep_results=2, pin_target_file_reads=True, include_future_lookahead=True)
    assert ctx.pinned_reads == 1
    assert "PINNED_TARGET_CODE" in ctx.history_text
    assert ctx.action_kind == "error_recovery"
    assert "Fixed int32 overflow" in ctx.future_lookahead_text
    assert "UNRELATED_TASK_TWO_REPLY" not in ctx.future_lookahead_text

    # Also check direct helper boundary
    la = build_future_lookahead_context(msgs, 1)
    assert "Edit(" in la and "Fixed int32 overflow" in la and "UNRELATED_TASK_TWO_REPLY" not in la


def test_deterministic_unseen_symbol_gate_and_crisp_inspect_floor():
    """Verify 0ms Magic-Symbol gate catches ungrounded symbols/paths/lines and allows grounded & CS terms."""
    from scripts.v5_distill.gates import detect_unseen_symbols

    hist = "[Step 0 | USER]\nAuth login fails intermittently in src/auth.ts."
    act = "Tool Calls:\nRead({'file_path': 'src/auth.ts'})"

    # Magic symbol + unseen path + unseen line number -> MUST flag!
    bad = "I suspect `validateSession` in src/token_cache.ts around line 42 has a ms/s expiry mismatch in compute_secret_hash."
    r_bad = detect_unseen_symbols(bad, hist, act)
    assert r_bad.flagged is True
    assert "validateSession" in r_bad.unseen_symbols
    assert "compute_secret_hash" in r_bad.unseen_symbols
    assert "src/token_cache.ts" in r_bad.unseen_paths
    assert "line 42" in r_bad.unseen_line_numbers

    # Grounded + common CS terms -> MUST pass cleanly!
    good = "The user reported intermittent login failures in src/auth.ts, so I will read src/auth.ts first to inspect the auth flow and any ValueError or edge_case handling."
    r_good = detect_unseen_symbols(good, hist, act)
    assert r_good.flagged is False and r_good.all_unseen == []

    # Crisp 1-sentence inspect rewrite (~68 chars vs 100-char Stage 1) MUST pass Tier 1 substance floor!
    t1 = run_tier1_gates(
        base_think="I will read src/auth.ts now to locate the intermittent login bug first.",
        stage1_reasoning="Login fails intermittently in src/auth.ts, so I need to inspect src/auth.ts first before editing.",
        expected_lang="en",
    )
    assert t1.passed is True, t1.reasons


# ---- #110: findings of the three pre-train reviews ----

GOOD_1 = ("Before editing anything, I will read index.html directly to verify the current DOM "
          "structure and make sure no existing layout pieces are overwritten.")
GOOD_2 = ("Looking directly at the preview screenshot, vertical margins around the hero heading "
          "are imbalanced, so I will write the updated styles.css to tighten spacing cleanly.")
LOOP_1 = ("Let me brainstorm what to inspect:\n- Add a check on file A? No.\n- Add a check on file B? No.\n"
          "- Add a check on file C? No.\nInspect index.html.")
REF_1 = "Inspect index.html first so we preserve the existing structure before editing."
REF_2 = "The hero preview shows uneven spacing around the title, so I will write styles.css next."
PASS_10 = {"scores": {"premise_coverage": 3, "progress_no_loop": 3, "action_alignment": 2, "style_and_depth": 2}, "total": 10,
           "missing_points": [], "invented_premise": False, "hindsight_leak": False, "action_mismatch": False, "feedback": ""}


def _verify_folder(tmp_path: Path):
    """Two queued turns of one session with their Stage 1 rows, ready for `verify_stage2_batch`."""
    img_dir = tmp_path / "images_v7"
    img_dir.mkdir()
    (img_dir / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    inp = tmp_path / "sess.jsonl"
    inp.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in _sample_sessions(img_dir / "preview.png")) + "\n", encoding="utf-8")
    queue, _ = extract_queue(input_jsonl=inp, scope="all", v4_dir=None, train_only=False)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "queue.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in queue) + "\n", encoding="utf-8")
    stage1 = [{"turn_key": q["turn_key"], "session_id": q["session_id"], "msg_index": q["msg_index"], "reasoning": ref, "key_points": [ref]}
              for q, ref in zip(queue, (REF_1, REF_2))]
    (out_dir / "stage1.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in stage1) + "\n", encoding="utf-8")
    return inp, out_dir, queue, PipelineConfig(workers=1, max_retries=3, images_dir=img_dir)


def _outputs(path: Path, *rows: dict[str, Any]) -> Path:
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return path


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def _cli():
    import importlib.util
    spec = importlib.util.spec_from_file_location("guided_rewrite_cli", ROOT / "scripts" / "06_guided_thinking_rewrite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_tier1_rejects_template_tags_and_an_echo_of_the_stage2_prompt():
    assert run_tier1_gates(GOOD_1, REF_1).passed
    for bad, reason in (
        (GOOD_1 + "\n<tool_call>", "template_tag"),
        (GOOD_1 + " <|im_end|>", "template_tag"),
        (GOOD_1 + "\n\n### Next Action You Are About To Execute\nTool Calls:", "prompt_scaffold"),
        ("The draft failed review because it repeated the notes. " + GOOD_1, "prompt_scaffold"),
        ("Required points (all must be covered): read the page first. " + GOOD_1, "prompt_scaffold"),
    ):
        res = run_tier1_gates(bad, REF_1)
        assert not res.passed and any(r.startswith(reason) for r in res.reasons), (bad, res.reasons)
    # "the draft" alone is an ordinary word: 13 of the 2,068 accepted rewrites of 2026-12-28 use it
    assert run_tier1_gates("The draft bake took 1m36s and the outputs look right. " + GOOD_1, REF_1).passed


def test_tier1_floor_stops_growing_with_a_long_reference():
    ref = " ".join(f"Point {i}: the loader reads module number {i} before the cache for it is warm." for i in range(50))
    assert len(ref) > 3000
    cand = " ".join(f"Module {w} loads before its cache is ready, so its first read must come from disk." for w in
                    ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot"))
    assert 400 < len(cand) < 0.5 * len(ref)
    assert not any(r.startswith("too_short") for r in run_tier1_gates(cand, ref).reasons)
    assert any(r.startswith("too_short") for r in run_tier1_gates(cand[:170], ref).reasons)
    assert not any(r.startswith("too_short") for r in run_tier1_gates(cand[:200], ref).reasons)


def test_tier1_v52_short_exact_copy_is_allowed_but_long_copied_text_is_not():
    short = "Read parser.py to confirm the header before editing."
    assert run_tier1_gates(short, short).passed
    long_ref = (
        "The parser drops the last row when EOF has no newline, so I will read parser.py first "
        "to confirm the exact slice condition before patching. After that I will run the focused "
        "parser tests, inspect any failure output, and only then adjust the loop boundary. The "
        "change must preserve the existing empty-input behavior and the trailing-delimiter path, "
        "so I will compare both fixtures before and after the edit and keep the fix narrowly scoped."
    )
    assert len(long_ref) > 400
    assert not run_tier1_gates(long_ref, long_ref).passed


def test_tier1_v52_self_check_requires_hesitation_syntax_not_the_noun_wait():
    noun_wait = (
        "The network-idle wait lets the worker drain its queue before the retry begins. "
        "A second wait covers the uploader while it flushes pending chunks. "
        "The scheduler records each wait so the supervisor can see the idle interval. "
        "Finally, the idle wait ends when the socket reports ready again."
    )
    res = run_tier1_gates(noun_wait, "Check the network-idle wait in the worker and verify the retry path.")
    assert res.passed, res.reasons
    hesitation = noun_wait + " Wait! The first socket is still open."
    assert any(r.startswith("excessive_self_check_markers") for r in run_tier1_gates(hesitation, "x").reasons) is False
    repeated = " ".join(["Wait, I should check that."] * 4) + " " + noun_wait
    assert any(r.startswith("excessive_self_check_markers") for r in run_tier1_gates(repeated, "x").reasons)


def test_tier1_v52_meta_leak_allows_claude_glass_and_stage_1_as_a_process_phase():
    glass = (
        "The landscape study references a Claude glass, the dark convex mirror painters used to "
        "check tonal values, before I adjust the color tokens for the gallery panel."
    )
    assert run_tier1_gates(glass, "Check the gallery color tokens against the reference.").passed
    process = (
        "We are in stage 1 of the build pipeline, so I will run the parser tests before changing "
        "the boundary condition and then verify the build."
    )
    assert run_tier1_gates(process, "Run parser tests before changing the boundary condition.").passed


def test_verify_refuses_outputs_that_belong_to_another_folder(tmp_path: Path):
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)
    judge = MockProvider("mock-judge", lambda _c: json.dumps(PASS_10))
    foreign = {"turn_key": "0123456789abcdef::m7::e3b0c44298fc", "attempt": 1, "base_think": GOOD_1}
    with pytest.raises(ValueError, match="none of the 1 outputs"):
        verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=_outputs(tmp_path / "a.jsonl", foreign),
                            judge_provider=judge, config=cfg)
    mixed = _outputs(tmp_path / "b.jsonl", foreign, {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": GOOD_1})
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=mixed, judge_provider=judge, config=cfg)
    assert run["accepted"] == 1 and run["stage3_batch_run"]["outputs_not_in_queue"] == 1


def test_a_retry_record_survives_an_interrupted_verification(tmp_path: Path):
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)
    outputs = _outputs(tmp_path / "att1.jsonl",
                       {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": LOOP_1},
                       {"turn_key": queue[1]["turn_key"], "attempt": 1, "base_think": GOOD_2.replace("so I", "so I دریافت")})

    def interrupted(_call: dict[str, Any]) -> str:  # the stray Persian word sends the second turn to the language review
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=outputs,
                            judge_provider=MockProvider("mock-judge", interrupted), config=cfg)
    retry = out_dir / "stage2_retry_batch_input.jsonl"
    assert retry.exists(), "the retry record of the first turn was held in memory only"
    assert [(r["turn_key"], r["attempt"]) for r in _rows(retry)] == [(queue[0]["turn_key"], 2)]

    def judge(call: dict[str, Any]) -> str:
        if "Detected Unexpected Scripts" in call["user_prompt"]:
            return json.dumps({"intentional": False, "reason": "stray token", "revised_text": GOOD_2})
        return json.dumps(PASS_10)

    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=outputs,
                              judge_provider=MockProvider("mock-judge", judge), config=cfg)
    assert run["accepted"] == 1
    assert [(r["turn_key"], r["attempt"]) for r in _rows(retry)] == [(queue[0]["turn_key"], 2)]


def test_a_dpo_pair_needs_a_draft_that_was_really_rejected(tmp_path: Path):
    """A judge-9 draft is no negative. Under v5.2 a short exact Stage 1 copy passes the gates, so it is accepted here."""
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)

    def judge(call: dict[str, Any]) -> str:
        if "margins look slightly off" in call["user_prompt"]:
            return json.dumps(PASS_10 | {"total": 9, "missing_points": ["Fix uneven hero spacing in styles.css"]})
        return json.dumps(PASS_10)

    provider = MockProvider("mock-judge", judge)
    first = _outputs(tmp_path / "att1.jsonl",
                     {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": REF_1},
                     {"turn_key": queue[1]["turn_key"], "attempt": 1, "base_think": "The margins look slightly off around the hero heading in the preview, so the stylesheet is next."})
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=first, judge_provider=provider, config=cfg)
    assert run["accepted"] == 1 and run["stage3_batch_run"]["queued_for_retry"] == 1
    second = _outputs(tmp_path / "att2.jsonl",
                      {"turn_key": queue[0]["turn_key"], "attempt": 2, "base_think": GOOD_1},
                      {"turn_key": queue[1]["turn_key"], "attempt": 2, "base_think": GOOD_2})
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=second, judge_provider=provider, config=cfg)
    assert run["accepted"] == 2 and run["dpo_pairs"] == 0


def test_an_output_cut_at_the_token_cap_is_sent_back(tmp_path: Path):
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)
    outputs = _outputs(tmp_path / "att1.jsonl", {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": GOOD_1, "finish_reason": "length"})
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=outputs,
                              judge_provider=MockProvider("mock-judge", lambda _c: json.dumps(PASS_10)), config=cfg)
    assert run["accepted"] == 0
    assert "cut_at_token_cap" in _rows(out_dir / "stage2_retry_batch_input.jsonl")[0]["user_prompt"]


def test_the_llama_client_records_why_the_output_ended(monkeypatch):
    import argparse
    import io
    from scripts import llama_stage2_batch as llama

    reply = {"choices": [{"message": {"content": GOOD_1}, "finish_reason": "length"}], "usage": {"prompt_tokens": 9, "completion_tokens": 1536}}
    monkeypatch.setattr(llama.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(json.dumps(reply).encode("utf-8")))
    args = argparse.Namespace(max_new_tokens=4096, model_name="m", temperature=0.6, top_p=0.95, top_k=20, min_p=0.0, timeout_s=5,
                              attempt=1, concurrency=1, model_tag="t")
    row = llama.call_llama_server("http://127.0.0.1:1/v1/chat/completions", {"turn_key": "k", "system_prompt": "s", "user_prompt": "u"}, None, args)
    assert row["finish_reason"] == "length"


def test_pass_rates_are_shares_of_the_turns_that_were_tried(tmp_path: Path):
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)
    outputs = _outputs(tmp_path / "att1.jsonl",
                       {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": LOOP_1},
                       {"turn_key": queue[1]["turn_key"], "attempt": 1, "base_think": GOOD_2})
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=outputs,
                              judge_provider=MockProvider("mock-judge", lambda _c: json.dumps(PASS_10)), config=cfg)
    assert (run["turns_tried"], run["accepted"], run["in_retry_queue"]) == (2, 1, 1)
    assert run["pass_at_1_rate"] == 0.5 and run["pass_at_3_rate"] == 0.5


def test_apply_counts_the_accepted_rewrites_that_matched_no_turn(tmp_path: Path):
    inp, out_dir, queue, _cfg = _verify_folder(tmp_path)
    accepted = _outputs(out_dir / "accepted.jsonl",
                        {"turn_key": queue[0]["turn_key"], "final_think": GOOD_1, "score": 10},
                        {"turn_key": "0123456789abcdef::m7::e3b0c44298fc", "final_think": GOOD_2, "score": 10})
    stats = apply_accepted_rewrites(input_jsonl=inp, accepted_jsonl=accepted, output_jsonl=tmp_path / "applied.jsonl")
    assert (stats["turns_replaced"], stats["rewrites_unapplied"], stats["rewrites_applied_twice"]) == (1, 1, 0)
    assert _cli().main(["apply", "--input", str(inp), "--accepted", str(accepted), "--output", str(tmp_path / "applied2.jsonl")]) == 2


def test_a_judge_error_names_its_turn_and_leaves_the_output_for_the_next_pass(tmp_path: Path):
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)
    outputs = _outputs(tmp_path / "att1.jsonl", {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": GOOD_1})

    def broken(_call: dict[str, Any]) -> str:
        raise RuntimeError("judge returned no JSON")

    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=outputs,
                              judge_provider=MockProvider("mock-judge", broken), config=cfg)
    assert run["stage3_batch_run"]["errors_this_pass"] == 1 and run["accepted"] == 0
    assert [(r["turn_key"], r["attempt"]) for r in _rows(out_dir / "stage3_errors.jsonl")] == [(queue[0]["turn_key"], 1)]
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=outputs,
                              judge_provider=MockProvider("mock-judge", lambda _c: json.dumps(PASS_10)), config=cfg)
    assert run["accepted"] == 1


def test_a_v4_folder_that_is_named_and_not_there_is_an_error(tmp_path: Path):
    from scripts.v5_distill.extractor import load_v4_split_sessions
    assert load_v4_split_sessions(None) == (set(), set())
    with pytest.raises(FileNotFoundError):
        load_v4_split_sessions(tmp_path / "processed_r2g_v4_typo")
    (tmp_path / "v4").mkdir()
    (tmp_path / "v4" / "train.jsonl").write_text(json.dumps({"metadata": {"session": "a"}}) + "\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="val.jsonl"):
        load_v4_split_sessions(tmp_path / "v4")


def test_the_command_line_reads_a_queue_row_that_holds_a_line_separator(tmp_path: Path):
    inp, out_dir, queue, _cfg = _verify_folder(tmp_path)
    q_path = _outputs(out_dir / "queue.jsonl", *[q | {"note": "first\u2028second"} for q in queue])
    assert _cli().main(["verify-blindness", "--input", str(inp), "--queue", str(q_path)]) in (0, 2)


def test_judge_errors_make_the_verify_command_fail(tmp_path: Path, monkeypatch):
    cli = _cli()
    monkeypatch.setattr(cli, "_load_dotenv_files", lambda _files: None)
    monkeypatch.setattr(cli, "_make_provider", lambda **_k: None)
    for errors, code in ((0, 0), (3, 2)):
        monkeypatch.setattr(cli, "verify_stage2_batch", lambda **_k: {"stage3_batch_run": {"errors_this_pass": errors}})
        assert cli.main(["verify-stage2-batch", "--input", "i", "--out-dir", str(tmp_path), "--stage2-outputs", "o"]) == code


def test_apply_leaves_out_a_rewrite_that_names_what_the_real_session_does_not_hold(tmp_path: Path):
    """#110: the rewriter saw `.agent/` and `tmp/agent-work` where the session has other names, and the taught call uses the real ones."""
    from scripts.v5_distill.extractor import compute_session_id, make_turn_key

    def session(rules_file: str) -> dict[str, Any]:
        return {"metadata": {"source": "claude", "model": "claude-opus-5-6"}, "messages": [
            {"role": "user", "content": f"Follow {rules_file} and fix the hero spacing."},
            {"role": "assistant", "reasoning_content": "old thought one", "content": "", "tool_calls": [
                {"id": "a", "type": "function", "function": {"name": "Read", "arguments": json.dumps({"path": rules_file})}}]},
            {"role": "tool", "tool_call_id": "a", "content": "rules"},
            {"role": "assistant", "reasoning_content": "old thought two", "content": "done", "tool_calls": []},
        ]}

    sessions = [session("CLAUDE.md"), session("AGENTS.md")]
    inp = tmp_path / "sess.jsonl"
    inp.write_text("\n".join(json.dumps(s) for s in sessions) + "\n", encoding="utf-8")

    def key(s: dict[str, Any], i: int) -> str:
        return make_turn_key(compute_session_id(s["messages"]), i, s["messages"][i]["reasoning_content"])

    reads_rules = "The rules of this repository are in AGENTS.md, so I read that file before I touch the stylesheet."
    accepted = _outputs(tmp_path / "accepted.jsonl",
                        {"turn_key": key(sessions[0], 1), "final_think": reads_rules, "score": 10},  # the real file is CLAUDE.md
                        {"turn_key": key(sessions[0], 3), "final_think": "The spacing is fixed, so I report it.", "score": 10},
                        {"turn_key": key(sessions[1], 1), "final_think": reads_rules, "score": 10})  # here AGENTS.md is the real file
    out = tmp_path / "applied.jsonl"
    stats = apply_accepted_rewrites(input_jsonl=inp, accepted_jsonl=accepted, output_jsonl=out)
    assert (stats["turns_replaced"], stats["rewrites_naming_sanitised_names"], stats["rewrites_unapplied"]) == (2, 1, 0)
    first, second = _rows(out)
    assert first["messages"][1]["reasoning_content"] == "old thought one" and "v5_source" not in first["messages"][1]
    assert first["messages"][3]["reasoning_content"] == "The spacing is fixed, so I report it."
    assert second["messages"][1]["reasoning_content"] == reads_rules


def test_the_colab_runner_marks_an_output_that_used_all_of_its_tokens():
    assert colab_s2.finish_reason(1536, 1536) == "length"
    assert colab_s2.finish_reason(1535, 1536) == "stop"


def test_an_output_that_is_in_the_file_twice_is_judged_once(tmp_path: Path):
    inp, out_dir, queue, cfg = _verify_folder(tmp_path)
    row = {"turn_key": queue[0]["turn_key"], "attempt": 1, "base_think": GOOD_1}
    judge = MockProvider("mock-judge", lambda _c: json.dumps(PASS_10))
    run = verify_stage2_batch(input_jsonl=inp, out_dir=out_dir, stage2_outputs_jsonl=_outputs(tmp_path / "att1.jsonl", row, row),
                              judge_provider=judge, config=cfg)
    assert run["stage3_batch_run"]["verified"] == 1 and len(_rows(out_dir / "accepted.jsonl")) == 1


def _unique_routine_text() -> str:
    """Long, non-repetitive text that passes loop gates but exceeds the routine efficiency ceiling."""
    return "\n\n".join([
        "Reading the manifest first to confirm which components receive the new build flag before editing the bundler configuration.",
        "Inspecting the deployment notes because the previous port override belongs to the scheduler process rather than the web listener.",
        "Following the request mentions a dark header, so the stylesheet tokens are the right place to begin this layout repair.",
        "Locating the fixture directory will show whether the golden snapshots already encode the expected pagination behavior.",
        "Checking the smoke script explains why its cleanup routine succeeds while the integration harness leaves stray sockets behind.",
        "The type checker error points at the adapter interface, making the transport contract the next file worth opening.",
        "Opening the migration changelog should confirm whether the nullable column was introduced before or after the index rebuild.",
        "Tracing the route table is quicker than guessing where the authentication middleware redirects expired sessions.",
        "Reviewing the cache invalidation path will tell me if the stale banner originates in the worker or the proxy layer.",
        "The failing benchmark references a missing fixture, so the data loader configuration deserves a closer look before cleanup.",
    ])


def test_tier1_caps_overlong_reasoning_for_routine_actions_only():
    ref = "Read index.html to check the current heading markup before editing it."
    long_think = _unique_routine_text()
    assert len(long_think) > 700
    very_long = long_think + "\n\n" + "\n\n".join(
        f"Checking module {i} shows handler {i} keeps its own queue state while worker {i} drains batch {i} through the scheduler."
        for i in range(30)
    )
    assert len(very_long) > 2500

    inspect = run_tier1_gates(very_long, ref, expected_lang="en", action_kind="inspect")
    assert not inspect.passed
    assert any(r.startswith("overlong_for_routine_action") for r in inspect.reasons), inspect.reasons
    assert inspect.metrics["routine_cap_chars"] == 700

    command = run_tier1_gates(very_long, ref, expected_lang="en", action_kind="command")
    assert not command.passed
    assert any(r.startswith("overlong_for_routine_action") for r in command.reasons), command.reasons
    assert command.metrics["routine_cap_chars"] == 2500

    # Complex edits and error recovery keep progressive depth with no routine cap.
    edit = run_tier1_gates(long_think, ref, expected_lang="en", action_kind="edit_write")
    assert edit.passed, edit.reasons
    recovery = run_tier1_gates(long_think, ref, expected_lang="en", action_kind="error_recovery")
    assert recovery.passed, recovery.reasons

    # A crisp inspection below the ceiling passes.
    short = "I will read index.html to confirm the heading markup before editing it."
    assert run_tier1_gates(short, ref, expected_lang="en", action_kind="inspect").passed


def test_stage_prompts_require_decision_first_concision_and_action_kind_budget():
    stage1 = STAGE1_SYSTEM_PROMPT.lower()
    assert "minimum" in stage1 and "stop" in stage1 and "decide and act" in stage1
    stage2 = STAGE2_SYSTEM_PROMPT.lower()
    assert "minimum" in stage2 and "stop" in stage2 and "do not restate" in stage2
    judge = JUDGE_SYSTEM_PROMPT.lower()
    assert "efficiency is part of quality" in judge and "routine" in judge and "shorter" in judge

    _, stage1_user = build_stage1_messages(
        "history", "Tool Calls:\nRead({'file_path': 'index.html'})", "notes", "en", action_kind="inspect")
    assert "ROUTINE INSPECTION" in stage1_user
    assert "hard ceiling 700" in stage1_user

    _, stage2_user = build_stage2_messages(
        "history", "Tool Calls:\nRead({'file_path': 'index.html'})",
        "I need to see the heading markup first.", ["Read index.html"], "en", action_kind="inspect")
    assert "Efficiency target: routine inspection" in stage2_user
    assert "hard ceiling 700" in stage2_user

    # Without an action kind the prompts still carry the general decision-first rule.
    _, plain_user = build_stage1_messages("history", "action", "notes", "en")
    assert "Stop once the next action is justified" in plain_user
    _, stage1_cmd = build_stage1_messages(
        "history", "Tool Calls:\nBash({'command': 'npm test'})", "notes", "en", action_kind="command")
    assert "hard ceiling 2,500" in stage1_cmd
    _, stage2_cmd = build_stage2_messages(
        "history", "Tool Calls:\nBash({'command': 'npm test'})", "Run the suite and inspect the failure.",
        ["Bash npm test"], "en", action_kind="command")
    assert "hard ceiling 2,500" in stage2_cmd


def test_opus55_behavioral_roi_ranks_by_edit_recovery_density_and_excludes_existing_queue(tmp_path):
    """#110: opus55_behavioral_roi excludes already-queued sessions, drops low-edit sessions,
    prioritizes non-mip-research repos, and ranks by Edit + Error-Recovery density."""
    def _sess(prompt: str, repo: str, n_edits: int, add_error: bool = True) -> dict:
        msgs: list[dict] = [{"role": "user", "content": prompt}]
        cid = 1
        msgs.append({
            "role": "assistant", "content": "", "reasoning_content": "",
            "tool_calls": [{"id": f"c{cid}", "type": "function", "function": {"name": "Read", "arguments": {"file_path": f"<REPO>/{repo}/app.py"}}}],
        })
        msgs.append({"role": "tool", "tool_call_id": f"c{cid}", "content": "def f(): return 1"})
        cid += 1
        if add_error:
            msgs.append({
                "role": "assistant", "content": "", "reasoning_content": "",
                "tool_calls": [{"id": f"c{cid}", "type": "function", "function": {"name": "Bash", "arguments": {"command": "pytest tests/ -q"}}}],
            })
            msgs.append({"role": "tool", "tool_call_id": f"c{cid}", "content": "FAILED tests/test_app.py::test_f\nAssertionError: 1 != 2"})
            cid += 1
        for k in range(n_edits):
            msgs.append({
                "role": "assistant", "content": "", "reasoning_content": "",
                "tool_calls": [{"id": f"c{cid}", "type": "function", "function": {"name": "Edit", "arguments": {"file_path": f"<REPO>/{repo}/app_{k}.py", "old_string": "1", "new_string": "2"}}}],
            })
            msgs.append({"role": "tool", "tool_call_id": f"c{cid}", "content": "ok"})
            cid += 1
        msgs.append({"role": "assistant", "content": "Fixed all failing assertions and verified pytest passes cleanly.", "reasoning_content": ""})
        return {"metadata": {"source": "claude", "model": "claude-opus-5-5"}, "messages": msgs}

    # Build 4 sessions (ensure none falls into the 10% v5.1 deterministic holdout by choosing prompts carefully)
    s_excl = _sess("fix existing queued session prompt alpha 101", "Lanta-skill", 4)
    s_nonmip = _sess("fix non-mip repository bug beta 202", "Lanta-skill", 3)
    s_mip = _sess("fix mip research module gamma 303", "mip-research", 4)
    s_low = _sess("tiny single edit session delta 404", "Lanta-skill", 1)

    # Guarantee none of the 4 test sessions is skipped by _is_v51_val_session
    from scripts.v5_distill.extractor import _is_v51_val_session, compute_session_id
    for label, s in [("excl", s_excl), ("nonmip", s_nonmip), ("mip", s_mip), ("low", s_low)]:
        idx = 0
        while _is_v51_val_session(compute_session_id(s["messages"])):
            idx += 1
            s["messages"][0]["content"] = f"{label} adjusted prompt {idx}"

    inp = tmp_path / "norm.jsonl"
    inp.write_text("\n".join(json.dumps(s) for s in (s_excl, s_nonmip, s_mip, s_low)) + "\n", encoding="utf-8")
    excl_q = tmp_path / "existing_q.jsonl"
    excl_q.write_text(json.dumps({"session_id": compute_session_id(s_excl["messages"])}) + "\n", encoding="utf-8")

    # Budget allows only 1 session (~6-8 turns) to verify non-mip-research wins over mip-research
    q_one, stats_one = extract_queue(
        input_jsonl=inp, scope="opus55_behavioral_roi", v4_dir=None, train_only=True,
        max_turns=7, exclude_queues=[excl_q],
    )
    assert stats_one["scope"] == "opus55_behavioral_roi"
    picked_sids = {r["session_id"] for r in q_one}
    assert picked_sids == {compute_session_id(s_nonmip["messages"])}
    assert all(r["source_batch"] == "v5_1_behavioral_roi" for r in q_one)

    # Larger budget picks both non-mip and mip, while still excluding already-queued and low-edit (<3) sessions
    q_all, stats_all = extract_queue(
        input_jsonl=inp, scope="opus55_behavioral_roi", v4_dir=None, train_only=True,
        max_turns=100, exclude_queues=[excl_q],
    )
    all_sids = {r["session_id"] for r in q_all}
    assert all_sids == {compute_session_id(s_nonmip["messages"]), compute_session_id(s_mip["messages"])}
    assert compute_session_id(s_excl["messages"]) not in all_sids
    assert compute_session_id(s_low["messages"]) not in all_sids
    assert stats_all["selected_sessions"] == 2


@pytest.mark.parametrize("scope", ["opus55_long_horizon", "opus55_behavioral_roi"])
def test_v5_2_opus55_scopes_include_benchmark_by_default_and_exclude_on_request(tmp_path: Path, scope: str):
    def tool(i: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"role": "assistant", "reasoning_content": "", "content": "",
                "tool_calls": [{"id": f"c{i}", "type": "function",
                                "function": {"name": name, "arguments": args}}]}

    def result(i: int) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": f"c{i}", "content": "ok"}

    benchmark = {"metadata": {"source": "claude", "model": "claude-opus-5-5"}, "messages": [
        {"role": "user", "content": "In `<REPO>/Fable 5.2\\Benchmark\\f05 - Cron Parser`, implement the parser."},
        tool(1, "Read", {"file_path": "src/parser.py"}), result(1),
        tool(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}), result(2),
        tool(3, "Edit", {"file_path": "src/parser.py", "old_string": "b", "new_string": "c"}), result(3),
        tool(4, "Edit", {"file_path": "src/parser.py", "old_string": "c", "new_string": "d"}), result(4),
        {"role": "assistant", "reasoning_content": "", "content": "The parser implementation is complete and all checks pass cleanly."},
    ]}
    inp = tmp_path / f"{scope}_benchmark.jsonl"
    inp.write_text(json.dumps(benchmark) + "\n", encoding="utf-8")
    q, stats = extract_queue(input_jsonl=inp, scope=scope, v4_dir=None, train_only=False)
    assert q and stats["sessions_excluded_benchmark"] == 0
    q_excluded, stats_excluded = extract_queue(
        input_jsonl=inp, scope=scope, v4_dir=None, train_only=False, exclude_benchmark=True,
    )
    assert q_excluded == [] and stats_excluded["sessions_excluded_benchmark"] == 1


def test_v5_2_extractor_narrows_bash_hacks_and_uses_mutation_evidence(tmp_path: Path):
    from scripts.v5_distill import extractor as ex

    # A plain python probe is not a file-write hack; sed on a scratch path is not a repo mutation.
    assert ex._is_bash_file_hack('python -c "import sys; print(sys.version)"') is False
    assert ex._is_bash_file_hack("sed -i 's/a/b/' /tmp/scratch.txt") is False
    assert ex._is_bash_file_hack("sed -i 's/a/b/' src/parser.py") is True
    assert ex._is_bash_polling('{"command": "sleep 5 && npm test"}') is False
    assert ex._is_bash_polling('{"command": "sleep 5"}') is True
    assert ex._is_bash_polling('{"command": "while [ ! -f out ]; do sleep 2; done"}') is True

    def tool(i: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"role": "assistant", "reasoning_content": "", "content": "",
                "tool_calls": [{"id": f"c{i}", "type": "function",
                                "function": {"name": name, "arguments": args}}]}

    def result(i: int, text: str = "ok") -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": f"c{i}", "content": text}

    # Session A: two real edits plus two harmless python probes. Old BASH_FILE_HACK_RE counted the
    # probes as hacks and rejected the whole session (bash_file_hacks >= ew_calls).
    a = {"metadata": {"source": "claude", "model": "claude-opus-5-5"}, "messages": [
        {"role": "user", "content": "Fix the parser bug in src/parser.py and run checks."},
        tool(1, "Read", {"file_path": "src/parser.py"}), result(1, "def parse(x): return x"),
        tool(2, "Bash", {"command": 'python -c "import sys; print(sys.version)"'}), result(2, "3.11"),
        tool(3, "Edit", {"file_path": "src/parser.py", "old_string": "x", "new_string": "y"}), result(3),
        tool(4, "Bash", {"command": 'python -c "print(123)"'}), result(4, "123"),
        tool(5, "Edit", {"file_path": "src/parser.py", "old_string": "y", "new_string": "z"}), result(5),
        {"role": "assistant", "reasoning_content": "", "content": "The parser fix is complete and all checks pass cleanly."},
    ]}

    # Session B: one Edit + one sed mutation satisfies min_edits=2 when Bash mutations count as
    # edit evidence; StructuredOutput is a valid clean finish.
    b = {"metadata": {"source": "claude", "model": "claude-opus-5-5"}, "messages": [
        {"role": "user", "content": "Repair the route handler in src/app.py and format it."},
        tool(6, "Read", {"file_path": "src/app.py"}), result(6, "handler"),
        tool(7, "Edit", {"file_path": "src/app.py", "old_string": "a", "new_string": "b"}), result(7),
        tool(8, "Bash", {"command": "sed -i 's/b/c/' src/app.py"}), result(8),
        tool(9, "StructuredOutput", {"result": "done"}), result(9),
    ]}

    inp = tmp_path / "norm.jsonl"
    inp.write_text("\n".join(json.dumps(s) for s in (a, b)) + "\n", encoding="utf-8")
    q, stats = extract_queue(input_jsonl=inp, scope="opus55_long_horizon", v4_dir=None, train_only=False)
    assert stats["selected_sessions"] == 2, stats
    assert {x["session_id"] for x in q} == {compute_session_id(a["messages"]), compute_session_id(b["messages"])}


def test_v5_2_zerothink_target_scope_selects_opus56_and_fable(tmp_path: Path):
    """Zero-think Opus 5.6/Fable sessions need Stage 1/2 backfill instead of being dropped by the thinking-only extractor."""
    def tool(i: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"role": "assistant", "reasoning_content": "", "content": "",
                "tool_calls": [{"id": f"c{i}", "type": "function",
                                "function": {"name": name, "arguments": args}}]}

    def result(i: int) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": f"c{i}", "content": "ok"}

    sessions = []
    for model, prompt in (("claude-opus-5-6", "Fix the parser in src/parser.py and verify."),
                          ("claude-fable-5-2", "Repair the route in src/app.py and verify.")):
        sessions.append({"metadata": {"source": "claude", "model": model}, "messages": [
            {"role": "user", "content": prompt},
            tool(1, "Read", {"file_path": "src/parser.py"}), result(1),
            tool(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}), result(2),
            tool(3, "Edit", {"file_path": "src/parser.py", "old_string": "b", "new_string": "c"}), result(3),
            {"role": "assistant", "reasoning_content": "", "content": "The fix is complete and the checks pass cleanly."},
        ]})
    benchmark = {"metadata": {"source": "claude", "model": "claude-fable-5-2"}, "messages": [
        {"role": "user", "content": "In `<REPO>/Fable 5.2\\Benchmark\\f05 - Cron Parser`, implement the parser."},
        tool(1, "Read", {"file_path": "src/parser.py"}), result(1),
        tool(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}), result(2),
        tool(3, "Edit", {"file_path": "src/parser.py", "old_string": "b", "new_string": "c"}), result(3),
        {"role": "assistant", "reasoning_content": "", "content": "The parser is complete and the checks pass cleanly."},
    ]}
    inp = tmp_path / "zerothink_target.jsonl"
    inp.write_text("\n".join(json.dumps(s) for s in sessions + [benchmark]) + "\n", encoding="utf-8")
    q, stats = extract_queue(
        input_jsonl=inp, scope="zerothink_target", v4_dir=None, train_only=False,
        exclude_benchmark=True,
    )
    assert stats["scope"] == "zerothink_target"
    assert stats["selected_sessions"] == 2, stats
    assert stats["sessions_excluded_benchmark"] == 1
    assert {x["session_id"] for x in q} == {compute_session_id(s["messages"]) for s in sessions}
    assert all(x["source_batch"] == "v5_2_zerothink" for x in q)
    q_default, stats_default = extract_queue(
        input_jsonl=inp, scope="zerothink_target", v4_dir=None, train_only=False,
    )
    assert stats_default["sessions_excluded_benchmark"] == 0
    assert {x["session_id"] for x in q_default} == {
        compute_session_id(s["messages"]) for s in sessions + [benchmark]
    }


@pytest.mark.parametrize("scope", ["all", "tier_a", "pilot30"])
def test_v5_2_extract_queue_excludes_benchmark_sessions_for_every_non_legacy_scope(tmp_path: Path, scope: str):
    benchmark = {
        "metadata": {"source": "claude", "model": "claude-opus-5-6"},
        "messages": [
            {"role": "user", "content": "In `<REPO>/Fable 5.2\\Benchmark\\f05 - Cron Parser`, implement the parser."},
            {"role": "assistant", "reasoning_content": "I will write the complete parser now.", "content": "",
             "tool_calls": [{"id": "c1", "type": "function",
                             "function": {"name": "Write", "arguments": json.dumps(
                                 {"file_path": "src/parser.py", "content": "x" * 4200})}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "written"},
            {"role": "assistant", "reasoning_content": "The parser is written, so I will verify it with the tests.",
             "content": "The parser is complete and the checks pass cleanly.", "tool_calls": []},
        ],
    }
    inp = tmp_path / "benchmark.jsonl"
    inp.write_text(json.dumps(benchmark) + "\n", encoding="utf-8")
    q, stats = extract_queue(
        input_jsonl=inp, scope=scope, v4_dir=None, train_only=False, max_turns=None,
        exclude_benchmark=True,
    )
    assert q == []
    assert stats["sessions_excluded_benchmark"] == 1
    assert stats["selected_turns"] == 0
    q_included, stats_included = extract_queue(
        input_jsonl=inp, scope=scope, v4_dir=None, train_only=False, max_turns=None,
    )
    assert q_included and stats_included["sessions_excluded_benchmark"] == 0


def test_extract_cli_includes_benchmark_by_default_with_exclude_opt_out(tmp_path: Path):
    benchmark = {
        "metadata": {"source": "claude", "model": "claude-opus-5-6"},
        "messages": [
            {"role": "user", "content": "In `<REPO>/Fable 5.2\\Benchmark\\f05 - Cron Parser`, implement the parser."},
            {"role": "assistant", "reasoning_content": "I will write the complete parser now.", "content": "",
             "tool_calls": [{"id": "c1", "type": "function",
                             "function": {"name": "Write", "arguments": json.dumps(
                                 {"file_path": "src/parser.py", "content": "x" * 4200})}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "written"},
            {"role": "assistant", "reasoning_content": "The parser is written, so I will verify it with the tests.",
             "content": "The parser is complete and the checks pass cleanly.", "tool_calls": []},
        ],
    }
    inp = tmp_path / "cli_benchmark.jsonl"
    inp.write_text(json.dumps(benchmark) + "\n", encoding="utf-8")
    cli = _cli()

    out_in = tmp_path / "cli_included"
    base_args = [
        "extract", "--input", str(inp), "--scope", "all", "--v4-dir", "",
        "--include-val",
    ]
    assert cli.main([*base_args, "--out-dir", str(out_in)]) == 0
    stats_in = json.loads((out_in / "extract_stats.json").read_text(encoding="utf-8"))
    assert stats_in["selected_turns"] > 0
    assert stats_in["sessions_excluded_benchmark"] == 0
    assert _rows(out_in / "queue.jsonl")

    out_ex = tmp_path / "cli_excluded"
    assert cli.main([*base_args, "--out-dir", str(out_ex), "--exclude-benchmark"]) == 0
    stats_ex = json.loads((out_ex / "extract_stats.json").read_text(encoding="utf-8"))
    assert stats_ex["selected_turns"] == 0
    assert stats_ex["sessions_excluded_benchmark"] == 1
    assert _rows(out_ex / "queue.jsonl") == []


@pytest.mark.parametrize("prompt", [
    r"Build a multi-file Vite + React + TypeScript + Tailwind CSS app inside `<REPO>/Opus 5.6\Frontend-Benchmark\o17 - React + Tailwind Developer Documentation & API Reference Portal`.",
    r"Create a web app inside `<REPO>/Opus 5.6\Underspecified-Benchmark\u16 - Tactile Vinyl Record Collection App`. Go all out.",
    r"Read `problems.jsonl` in `<REPO>/Opus 5.6\Reasoning-Benchmark\r05 - Problems r049-r060`.",
])
def test_v5_2_benchmark_prompt_detection_covers_opus_packs(prompt: str):
    from scripts.v5_distill.extractor import is_benchmark_messages

    assert is_benchmark_messages([{"role": "user", "content": prompt}])
    assert not is_benchmark_messages([{"role": "user", "content": "<USER_REQUEST> ทำการ /t4-project-bootstrap </USER_REQUEST>"}])


def test_v5_2_zerothink_target_marks_thai_source_lang_and_counts_thai_turns(tmp_path: Path):
    def tool(i: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"role": "assistant", "reasoning_content": "", "content": "",
                "tool_calls": [{"id": f"c{i}", "type": "function",
                                "function": {"name": name, "arguments": args}}]}

    def result(i: int) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": f"c{i}", "content": "ok"}

    thai_session = {"metadata": {"source": "claude", "model": "claude-fable-5-2"}, "messages": [
        {"role": "user", "content": "แก้บั๊กตัวแยกวิเคราะห์ใน src/parser.py แล้วตรวจสอบให้ผ่าน"},
        tool(1, "Read", {"file_path": "src/parser.py"}), result(1),
        tool(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}), result(2),
        tool(3, "Edit", {"file_path": "src/parser.py", "old_string": "b", "new_string": "c"}), result(3),
        {"role": "assistant", "reasoning_content": "", "content": "แก้ไขตัวแยกวิเคราะห์เรียบร้อยแล้วและตรวจสอบผลลัพธ์ผ่านทั้งหมด"},
    ]}
    en_session = {"metadata": {"source": "claude", "model": "claude-opus-5-6"}, "messages": [
        {"role": "user", "content": "Fix the parser in src/parser.py and verify the result."},
        tool(4, "Read", {"file_path": "src/parser.py"}), result(4),
        tool(5, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}), result(5),
        tool(6, "Edit", {"file_path": "src/parser.py", "old_string": "b", "new_string": "c"}), result(6),
        {"role": "assistant", "reasoning_content": "", "content": "The parser fix is complete and the checks pass cleanly."},
    ]}
    inp = tmp_path / "thai_zerothink.jsonl"
    inp.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in (thai_session, en_session)) + "\n",
                   encoding="utf-8")
    q, stats = extract_queue(input_jsonl=inp, scope="zerothink_target", v4_dir=None, train_only=False)
    thai_sid = compute_session_id(thai_session["messages"])
    en_sid = compute_session_id(en_session["messages"])
    thai_turns = [x for x in q if x["session_id"] == thai_sid]
    en_turns = [x for x in q if x["session_id"] == en_sid]
    assert thai_turns and all(x["source_lang"] == "th" for x in thai_turns)
    assert en_turns and all(x["source_lang"] == "en" for x in en_turns)
    assert stats["thai_turns"] == len(thai_turns)


def test_v5_2_apply_accepts_legacy_turn_keys_from_v5_and_v51_queues(tmp_path: Path):
    from scripts.v5_distill.extractor import compute_legacy_session_id, compute_session_id, make_turn_key
    rec = {
        "metadata": {"source": "claude", "model": "claude-opus-5-6"},
        "messages": [
            {"role": "user", "content": "Fix the parser header and verify the failing test."},
            {"role": "assistant", "reasoning_content": "old thought one", "content": "", "tool_calls": [
                {"id": "a", "type": "function", "function": {"name": "Read", "arguments": json.dumps({"path": "parser.py"})}}]},
            {"role": "tool", "tool_call_id": "a", "content": "header"},
            {"role": "assistant", "reasoning_content": "old thought two", "content": "done", "tool_calls": []},
        ],
    }
    legacy = compute_legacy_session_id(rec["messages"])
    assert legacy != compute_session_id(rec["messages"])
    inp = tmp_path / "legacy_sess.jsonl"
    inp.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    accepted = _outputs(tmp_path / "legacy_accepted.jsonl", {
        "turn_key": make_turn_key(legacy, 1, "old thought one"),
        "final_think": "The parser header is understood, so I will fix and verify the failing test.",
        "score": 10,
    })
    out = tmp_path / "legacy_applied.jsonl"
    stats = apply_accepted_rewrites(input_jsonl=inp, accepted_jsonl=accepted, output_jsonl=out)
    assert (stats["turns_replaced"], stats["legacy_matches"], stats["rewrites_unapplied"]) == (1, 1, 0)
    assert _rows(out)[0]["messages"][1]["reasoning_content"].startswith("The parser header is understood")


def test_v5_2_extractor_exclusion_and_v4_split_guards_accept_legacy_ids(tmp_path: Path):
    from scripts.v5_distill.extractor import compute_legacy_session_id, compute_session_id
    def tool(i: int, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"role": "assistant", "reasoning_content": "", "content": "",
                "tool_calls": [{"id": f"c{i}", "type": "function",
                                "function": {"name": name, "arguments": args}}]}

    def result(i: int) -> dict[str, Any]:
        return {"role": "tool", "tool_call_id": f"c{i}", "content": "ok"}

    rec = {"metadata": {"source": "claude", "model": "claude-opus-5-5"}, "messages": [
        {"role": "user", "content": "Repair the parser bug in src/parser.py and run checks."},
        tool(1, "Read", {"file_path": "src/parser.py"}), result(1),
        tool(2, "Edit", {"file_path": "src/parser.py", "old_string": "a", "new_string": "b"}), result(2),
        tool(3, "Edit", {"file_path": "src/parser.py", "old_string": "b", "new_string": "c"}), result(3),
        {"role": "assistant", "reasoning_content": "", "content": "The parser repair is complete and all checks pass cleanly."},
    ]}
    legacy = compute_legacy_session_id(rec["messages"])
    assert legacy != compute_session_id(rec["messages"])
    inp = tmp_path / "legacy_extract.jsonl"
    inp.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    excl = tmp_path / "legacy_queue.jsonl"
    excl.write_text(json.dumps({"session_id": legacy}) + "\n", encoding="utf-8")
    q, stats = extract_queue(input_jsonl=inp, scope="opus55_long_horizon", v4_dir=None, train_only=False,
                             exclude_queues=[excl])
    assert stats["selected_sessions"] == 0 and not q
    v4 = tmp_path / "v4"
    v4.mkdir()
    (v4 / "train.jsonl").write_text("", encoding="utf-8")
    (v4 / "val.jsonl").write_text(json.dumps({"metadata": {"session": legacy}}) + "\n", encoding="utf-8")
    q2, stats2 = extract_queue(input_jsonl=inp, scope="opus55_long_horizon", v4_dir=v4, train_only=True)
    assert stats2["selected_sessions"] == 0 and not q2
