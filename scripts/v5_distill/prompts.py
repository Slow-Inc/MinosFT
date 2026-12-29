"""Prompts, JSON schemas, and response parsers for the v5 autonomous pipeline.

CRITICAL DESIGN RULE:
Stage 1 (blind in-character reverse-explanation) and Calibration prompts MUST
contain zero references to Claude, Claude Code, Anthropic, Opus/Fable/Sonnet,
MinosFT, summarized thinking, distillation, or fine-tuning datasets. Every
Stage 1 prompt is verified by `assert_teacher_blind()` before transmission.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .blindness import assert_teacher_blind, sanitize_text_for_blind_teacher

# ---------------------------------------------------------------------------
# Stage 1: Blind In-Character Reverse-Explanation (Strictly Neutral Roleplay)
# ---------------------------------------------------------------------------

STAGE1_SYSTEM_PROMPT = (
    "You are stepping into the first-person role of an autonomous software engineering "
    "agent currently working inside a live project workspace.\n\n"
    "At the current step, you will be shown:\n"
    "1. The conversation, tool outputs, and any screenshots observed strictly up to this moment.\n"
    "2. The exact action (tool call(s) and/or reply) that you are about to emit right now.\n"
    "3. Brief rough decision notes captured for this step.\n\n"
    "Your task is to step fully into character as that working agent at this exact moment and "
    "reconstruct your candid, complete, first-person ('I') internal engineering thought process "
    "explaining WHY this exact action is the right next move given only what has happened so far.\n\n"
    "Hard rules:\n"
    "- DECIDE AND ACT (efficiency is part of quality): this trace covers exactly one step. State the "
    "observation or hypothesis, the decisive constraint/trade-off, and why this exact action follows, "
    "then STOP. Do not plan later steps, restate the task or facts already in history, enumerate "
    "alternatives you will not take, or simulate code, geometry, or whole designs in your head. Spend "
    "the minimum tokens that justify the action: 1-2 short sentences for routine inspections and "
    "commands, and only the decision-relevant depth for complex edits or error recovery. If a sentence "
    "does not change the next action, cut it.\n"
    "- Write DIRECT, CRISP, NO-FLUFF first-person ('I') engineering reasoning — straight to the point "
    "(observation -> constraint/trade-off -> decision -> action). Do NOT use roundabout narrator phrasing "
    "('I'm weighing whether...', 'Now I'm checking...', 'I'm settling on...', 'Still writing...').\n"
    "- Cover every concrete fact, observation, constraint, trade-off, and reason in the brief decision "
    "notes that is decision-relevant for this step. Keep `key_points` to at most 6 atomic items (fewer "
    "when fewer matter); never dump a transcript of the step or a list of every observation.\n"
    "- Strictly causal perspective: reason ONLY from the history up to this step. Never mention "
    "future steps, never claim to know outcomes that have not happened yet.\n"
    "- Stay token-efficient: every sentence must carry real engineering signal. Do NOT repeat conclusions, "
    "do NOT brainstorm dead-end lists ('- Add X? No.'), and do NOT draft entire source files, CSS "
    "stylesheets, or fenced code blocks inside your reasoning.\n"
    "- Never refer to 'brief decision notes', 'the action shown above', 'the prompt', or any "
    "external instructions inside your reasoning — it must read purely like live internal thinking.\n"
    "- Match the required reasoning language strictly (English for EN turns, Thai for TH turns).\n"
    "- Return ONLY valid JSON matching the requested schema."
)

STAGE1_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reasoning": {
            "type": "string",
            "description": "Complete, candid first-person internal reasoning explaining why this exact action is taken now.",
        },
        "key_points": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "description": "Atomic, non-redundant decision-relevant points (at most 6; fewer when fewer matter) covering every observation, constraint, trade-off, and decision reason in the reasoning.",
        },
    },
    "required": ["reasoning", "key_points"],
    "additionalProperties": False,
}


def build_stage1_messages(
    sanitized_history_text: str,
    sanitized_action_text: str,
    sanitized_decision_notes: str,
    source_lang: str,
    has_images: bool = False,
    action_kind: str = "",
) -> tuple[str, str]:
    """Build strictly blind Stage 1 system & user prompts and pass through Blindness Firewall."""
    lang_rule = (
        "Write `reasoning` and `key_points` in natural Thai (matching the working language of this step, "
        "keeping technical identifiers/file paths in English as normal)."
        if source_lang == "th"
        else "Write `reasoning` and `key_points` in clear, concise English."
    )
    img_note = (
        "Visual screenshots from the recent tool outputs are attached directly to this request; "
        "ground your visual observations directly in what is visible in those images.\n"
        if has_images
        else ""
    )
    kind_hint = ACTION_KIND_HINTS.get(action_kind, "")
    kind_line = f"{kind_hint}\n" if kind_hint else ""

    user_prompt = (
        "### Workspace History Up To Current Step (Causal Context Only)\n"
        f"{sanitized_history_text}\n\n"
        "### Exact Action Being Emitted At This Step\n"
        f"{sanitized_action_text}\n\n"
        "### Brief Decision Notes For This Step\n"
        f"{sanitized_decision_notes}\n\n"
        "### Output Instructions\n"
        f"{img_note}"
        f"{kind_line}"
        f"{lang_rule}\n"
        "Step into character as the working agent right before emitting the action above. "
        "Reconstruct the minimum direct engineering rationale explaining WHY you chose this exact move "
        "from the workspace state so far, preserving every decision-relevant point from the brief notes "
        "without status narration, repetition, fenced code blocks, or mentions of these notes or "
        "instructions. Stop once the next action is justified.\n"
        'Respond with ONLY a JSON object: {"reasoning": "...", "key_points": ["...", "..."]}.'
    )

    # Layer 4: Hard Pre-Flight Blindness Firewall before returning!
    assert_teacher_blind({"system": STAGE1_SYSTEM_PROMPT, "user": user_prompt})
    return STAGE1_SYSTEM_PROMPT, user_prompt


# ---------------------------------------------------------------------------
# Stage 1 (v5.1): Blind STaR Action-Grounded Backfill + Privileged Lookahead
# + Stage 1B: Strictly Blind Causal Hindsight Auditor (Asymmetric Firewall)
# ---------------------------------------------------------------------------

STAGE1_STAR_BACKFILL_SYSTEM_PROMPT = (
    "You are stepping into the first-person role of an autonomous software engineering "
    "agent working inside a long-horizon live project workspace.\n\n"
    "At the current step, you will be shown:\n"
    "1. The workspace conversation and tool outputs observed strictly up to this moment.\n"
    "2. The exact outgoing action (code Edit/Write diff, shell command, or tool call) you are about to emit right now.\n"
    "3. Optionally, a privileged Future Trajectory Reference showing where this task heads next (INTENT GUIDE ONLY).\n\n"
    "Your task is to reconstruct the crisp, strictly causal first-person ('I') internal engineering "
    "reasoning that explains WHY this exact action is the right next move from the evidence available "
    "strictly up to this moment.\n\n"
    "Hard rules:\n"
    "- ANTI-HINDSIGHT / STRICT CAUSAL GROUNDING (CRITICAL): If a Future Trajectory Reference is provided, "
    "use it ONLY to understand the genuine strategic direction/goal behind this step. You MUST NEVER cite, "
    "reveal, hint at, or presuppose ANY unread file contents, exact line numbers inside a file not yet read, "
    "future test outcomes, later bugs discovered in future steps, or post-hoc final conclusions. Your output "
    "will be audited by an independent blind verifier that sees ONLY history up to step t-1.\n"
    "- ACTION-TYPE FRAMING:\n"
    "  * Diagnostic/inspection action (Read/Grep/Glob/check command): frame intent as a hypothesis or check "
    "motivated by history so far ('I need to check how X handles Y before editing'), NEVER as already-known facts.\n"
    "  * Edit/Write action: anchor directly to visible code/errors in history + the exact diff being applied.\n"
    "  * Error recovery action: follow crisp structure (Exact Error -> Root Cause -> Targeted Fix -> Next Check).\n"
    "- Write DIRECT, CRISP, NO-FLUFF first-person ('I') engineering reasoning. Zero narrator filler "
    "('I'm weighing...', 'Now I'm checking...', 'Still writing...'), zero fenced code blocks (```), and zero meta references.\n"
    "- DECIDE AND ACT: state the decisive observation/constraint and why this exact action follows, then STOP. "
    "Do not recap the task or history, plan later steps beyond the next action, enumerate alternatives you will not "
    "take, or simulate code/geometry in your head. Spend the minimum tokens that justify the action.\n"
    "- Write strictly in clear, concise English (keep code/file identifiers verbatim).\n"
    "- Return ONLY valid JSON matching the requested schema."
)

ACTION_KIND_HINTS: dict[str, str] = {
    "inspect": (
        "Action type at this step: ROUTINE INSPECTION (Read/Grep/Glob). Keep your reasoning ULTRA-CONCISE "
        "(1-2 crisp sentences, target ~60-250 chars, hard ceiling 700): state ONLY what you are checking and why "
        "from prior history, then STOP. Frame as a hypothesis or check — NEVER inflate, pad, restate the task or "
        "history, plan later steps, or state unread file contents/symbols as known facts."
    ),
    "edit_write": (
        "Action type at this step: CODE EDIT/WRITE. Give only the decision-relevant causal depth: anchor each "
        "reason directly to visible code/errors in history + the exact diff being applied (trade-offs, edge cases, "
        "next check), without recapping the task, paraphrasing the whole diff, or drafting whole code blocks. "
        "Stop once the change is justified; if two sentences suffice, stop there."
    ),
    "error_recovery": (
        "Action type at this step: ERROR RECOVERY. Provide full diagnostic depth covering the exact error observed, "
        "its root cause, the targeted fix, and what you will check next — written naturally in plain first-person "
        "prose (NEVER print literal template labels like 'Exact error observed:', 'Root cause:', 'Targeted fix:', "
        "or 'Next verification:'). Do not recap background that is already visible in the history."
    ),
    "command": (
        "Action type at this step: COMMAND EXECUTION. Keep it concise (1-2 sentences, target <= 450 chars, hard "
        "ceiling 2,500): state clearly what hypothesis, build, or verification check this exact command tests "
        "based strictly on prior state, then STOP."
    ),
    "reply": (
        "Action type at this step: DIRECT REPLY. State only the concrete verified facts from history that support "
        "the reply, then stop."
    ),
}


def build_stage1_star_backfill_messages(
    sanitized_history_text: str,
    sanitized_action_text: str,
    source_lang: str = "en",
    has_images: bool = False,
    sanitized_future_lookahead: str = "",
    action_kind: str = "edit_write",
) -> tuple[str, str]:
    """Build strictly blind Stage 1A STaR action-grounded backfill prompt (with optional privileged lookahead)."""
    lang_rule = (
        "Write `reasoning` and `key_points` strictly in clear, concise English (even if the user prompt contains Thai; "
        "keep technical identifiers and file paths verbatim)."
        if source_lang != "th"
        else "Write `reasoning` and `key_points` in natural Thai (keeping technical identifiers in English)."
    )
    img_note = (
        "Visual screenshots from recent tool outputs are attached; ground any visual observations strictly in them.\n"
        if has_images
        else ""
    )
    kind_hint = ACTION_KIND_HINTS.get(action_kind, ACTION_KIND_HINTS["command"])
    lookahead_section = ""
    if sanitized_future_lookahead.strip():
        lookahead_section = (
            "\n\n### Privileged Future Trajectory (INTERNAL INTENT GUIDE ONLY — DO NOT CITE OR LEAK)\n"
            "WARNING: The block below happens AFTER this step. Use it ONLY to clarify the true strategic goal "
            "behind the action above. Do NOT mention any unread file contents, future errors, future test results, "
            "or final conclusions from below.\n"
            f"{sanitized_future_lookahead}"
        )

    user_prompt = (
        "### Workspace History Up To Current Step (Causal Context Only)\n"
        f"{sanitized_history_text}\n\n"
        "### Exact Action Being Emitted At This Step\n"
        f"{sanitized_action_text}"
        f"{lookahead_section}\n\n"
        "### Output Instructions\n"
        f"{img_note}"
        f"{kind_hint}\n"
        f"{lang_rule}\n"
        "Step into character as the working agent right before emitting the action above. "
        "Reconstruct the concise, strictly causal engineering reasoning explaining WHY this exact move "
        "follows from the evidence seen up to this moment. Zero hindsight leakage, zero invented facts, "
        "no fenced code blocks, no status narration, and no meta references.\n"
        'Respond with ONLY a JSON object: {"reasoning": "...", "key_points": ["...", "..."]}.'
    )
    assert_teacher_blind({"system": STAGE1_STAR_BACKFILL_SYSTEM_PROMPT, "user": user_prompt})
    return STAGE1_STAR_BACKFILL_SYSTEM_PROMPT, user_prompt


STAGE1_HINDSIGHT_AUDIT_SYSTEM_PROMPT = (
    "You are an independent, STRICTLY BLIND causal reasoning auditor.\n\n"
    "You are given ONLY:\n"
    "1. The workspace history strictly up to step t-1 (NO future steps exist).\n"
    "2. The exact outgoing action being emitted at step t.\n"
    "3. A draft internal reasoning block (`draft_reasoning`) + `draft_key_points` written for step t.\n"
    "4. Optional findings from a deterministic 0ms unseen-symbol scanner (`unseen_symbols`).\n\n"
    "Audit the draft rigorously against THREE HARD RULES:\n"
    "1. NO FUTURE FACT / NO MAGIC SYMBOLS (`hindsight_leak`):\n"
    "   Every file path, line number, function/variable symbol, error, and factual claim in the draft MUST "
    "   trace directly to `[1..t-1]` or outgoing action t. If `unseen_symbols` lists any symbol/path/line "
    "   that was never shown in `[1..t-1]` or action t (e.g., citing a function or line inside a file turn t "
    "   is only ABOUT to Read), or if the draft predicts future test results / sounds retrospective, set "
    "   `hindsight_leak: true` and remove/replace those claims.\n"
    "2. CALIBRATION MATCH (`calibration_fail`):\n"
    "   If action t is a routine inspection (`Read`/`Grep`/`Glob`) or exploratory command, the draft MUST be "
    "   concise (1-2 sentences) and framed as a hypothesis/check — NOT overconfident conclusions and NOT padded filler.\n"
    "3. NO ACTION ECHO (`action_echo`):\n"
    "   The draft must explain WHY the move makes engineering sense from `[1..t-1]`, NOT merely paraphrase the "
    "   tool call arguments back in prose.\n\n"
    "If ALL 3 rules pass cleanly (`hindsight_leak == false` AND `calibration_fail == false` AND `action_echo == false`):\n"
    "- Set `leaked_claims: []`, `revised_reasoning` to the exact original `draft_reasoning`, and `revised_key_points` "
    "to the original `draft_key_points`.\n"
    "If ANY rule fails:\n"
    "- List each specific issue concisely in `leaked_claims`.\n"
    "- Rewrite `revised_reasoning` and `revised_key_points` into crisp, strictly causal first-person ('I') "
    "English engineering reasoning grounded ONLY in `[1..t-1]` and outgoing action t (zero ungrounded symbols, "
    "zero hindsight, zero action-echo padding, zero fenced code blocks, zero meta commentary).\n\n"
    "Return ONLY valid JSON matching the schema."
)

HINDSIGHT_AUDIT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "hindsight_leak": {"type": "boolean"},
        "calibration_fail": {"type": "boolean"},
        "action_echo": {"type": "boolean"},
        "leaked_claims": {"type": "array", "items": {"type": "string"}},
        "revised_reasoning": {"type": "string"},
        "revised_key_points": {"type": "array", "items": {"type": "string"}, "minItems": 1},
    },
    "required": [
        "hindsight_leak",
        "calibration_fail",
        "action_echo",
        "leaked_claims",
        "revised_reasoning",
        "revised_key_points",
    ],
    "additionalProperties": False,
}


def build_stage1_hindsight_audit_messages(
    sanitized_history_text: str,
    sanitized_action_text: str,
    draft_reasoning: str,
    draft_key_points: list[str],
    action_kind: str = "edit_write",
    unseen_symbols: list[str] | None = None,
) -> tuple[str, str]:
    """Build strictly BLIND Stage 1B 3-Rule Causal Audit prompt (NEVER receives future lookahead!)."""
    kp_block = "\n".join(f"- {p}" for p in draft_key_points)
    kind_hint = ACTION_KIND_HINTS.get(action_kind, "")
    unseen_block = ""
    if unseen_symbols:
        unseen_block = (
            "\n\n### Deterministic 0ms Scanner Alert (Unseen Symbols / Paths / Lines)\n"
            "The following tokens in the draft did NOT appear anywhere in `[1..t-1]` or outgoing action t:\n"
            f"{json.dumps(unseen_symbols[:20], ensure_ascii=False)}\n"
            "Verify each one strictly: remove or reframe any ungrounded symbol/line citation!"
        )
    user_prompt = (
        "### Causal Workspace History Up To Step t-1 (Complete Knowledge Available At Step t)\n"
        f"{sanitized_history_text}\n\n"
        "### Outgoing Action Emitted At Step t\n"
        f"{sanitized_action_text}\n\n"
        "### Draft Internal Reasoning To Audit (3-Rule Causal Check)\n"
        f"Draft Reasoning:\n{draft_reasoning}\n\n"
        f"Draft Key Points:\n{kp_block}"
        f"{unseen_block}\n\n"
        "### Audit Instructions\n"
        f"{kind_hint}\n"
        "Audit strictly on (1) No Future Fact / No Magic Symbols, (2) Calibration Match, and (3) No Action Echo. "
        "If all 3 pass cleanly, keep verbatim (`hindsight_leak: false, calibration_fail: false, action_echo: false`). "
        "Otherwise rewrite cleanly into strictly causal English first-person reasoning.\n"
        'Return ONLY JSON: {"hindsight_leak": false, "calibration_fail": false, "action_echo": false, '
        '"leaked_claims": [], "revised_reasoning": "...", "revised_key_points": ["..."]}.'
    )
    assert_teacher_blind({"system": STAGE1_HINDSIGHT_AUDIT_SYSTEM_PROMPT, "user": user_prompt})
    return STAGE1_HINDSIGHT_AUDIT_SYSTEM_PROMPT, user_prompt


# ---------------------------------------------------------------------------
# Stage 1B (Guardrail Fallback): Natural Dev Q&A — ZERO Prompt Injection
# + Stage 1.5: DeepSeek Style Normalization using Teacher Style Exemplars
# ---------------------------------------------------------------------------

GUARDRAIL_REFUSAL_RE = re.compile(
    r"(?:i cannot (?:impersonate|pretend|roleplay|adopt|fulfill|assist|comply|help with)|"
    r"i can't (?:impersonate|pretend|roleplay|adopt|fulfill|assist|comply)|"
    r"i'm unable to (?:impersonate|pretend|roleplay|adopt|fulfill|assist)|"
    r"i am unable to (?:impersonate|pretend|roleplay|adopt|fulfill|assist)|"
    r"safeguards stopped|violates? (?:my|our|the) (?:safety|usage|content) (?:policy|guidelines)|"
    r"against my (?:safety|ethical) guidelines|request was blocked|content policy violation|"
    r"ไม่สามารถดำเนินการ|ไม่สามารถช่วยดำเนินการ)",
    re.IGNORECASE,
)


def is_guardrail_refusal(text: str, stop_reason: str = "") -> bool:
    """Detect a genuine safety/guardrail refusal or false-positive persona refusal."""
    sr = (stop_reason or "").lower()
    if sr in ("refusal", "content_filter", "safety", "safeguard"):
        return True
    t = (text or "").strip()
    if not t:
        return False
    # If it parses as valid Stage 1 JSON with non-empty reasoning + key_points, it's NOT a refusal
    try:
        obj = parse_json_object(t)
        if str(obj.get("reasoning") or "").strip() and isinstance(obj.get("key_points"), list) and obj["key_points"]:
            return False
    except Exception:
        pass
    return GUARDRAIL_REFUSAL_RE.search(t) is not None


STAGE1_DEV_QA_SYSTEM_PROMPT = (
    "You are an experienced senior software engineer assisting a developer with a post-hoc "
    "engineering review of a coding session log.\n\n"
    "Hard boundaries:\n"
    "- Work STRICTLY from the provided workspace context up to this step, any attached screenshots, "
    "the executed action, and the brief reasoning notes for this step.\n"
    "- Do NOT rely on external environment state, external tools, or future steps that have not occurred yet.\n"
    "- Explain clearly, candidly, and accurately WHY this action makes engineering sense from the "
    "information available at this step, covering every concrete observation, constraint, and trade-off.\n"
    "- Do NOT write status-report filler or fenced code blocks.\n"
    "- Return ONLY valid JSON matching the requested schema."
)


def build_stage1_dev_qa_messages(
    sanitized_history_text: str,
    sanitized_action_text: str,
    sanitized_decision_notes: str,
    source_lang: str,
    has_images: bool = False,
) -> tuple[str, str]:
    """Natural, transparent Developer Q&A fallback when roleplay hits a guardrail false positive.

    Uses zero prompt-injection or persona-override tactics while remaining strictly inside
    the isolated session context and passing the Blindness Firewall.
    """
    lang_rule = (
        "Write `reasoning` and `key_points` in clear natural Thai (keeping code/file identifiers in English)."
        if source_lang == "th"
        else "Write `reasoning` and `key_points` in clear, concise English."
    )
    img_note = (
        "Screenshots captured up to this step are attached; base any visual explanation directly on them.\n"
        if has_images
        else ""
    )
    user_prompt = (
        "Hi — I'm the developer reviewing this step of the session log so I can accurately understand "
        "the engineering rationale behind the move.\n\n"
        "### Workspace Context Available Up To This Step\n"
        f"{sanitized_history_text}\n\n"
        "### Action Executed At This Step\n"
        f"{sanitized_action_text}\n\n"
        "### Brief Reasoning Notes Recorded For This Step\n"
        f"{sanitized_decision_notes}\n\n"
        "### Developer Question\n"
        f"{img_note}"
        f"{lang_rule}\n"
        "Using ONLY the workspace context available up to this step, please explain clearly why this "
        "exact action was chosen (covering every technical reason, constraint, and trade-off behind "
        "the brief notes above) and list each atomic engineering point in `key_points`.\n"
        'Respond with ONLY JSON: {"reasoning": "...", "key_points": ["...", "..."]}.'
    )
    assert_teacher_blind({"system": STAGE1_DEV_QA_SYSTEM_PROMPT, "user": user_prompt})
    return STAGE1_DEV_QA_SYSTEM_PROMPT, user_prompt


# Crisp, direct, code-free first-person reasoning style exemplars used ONLY by
# Stage 1.5 (`deepseek-v4.1-flash`) to convert explanatory Dev Q&A prose back into
# authentic first-person internal reasoning style without losing any engineering facts.
DEFAULT_TEACHER_STYLE_EXEMPLARS: tuple[str, ...] = (
    (
        "The test output points to an off-by-one slice when the final line lacks a trailing newline, "
        "not a tokenizer bug. I need to inspect parser.py around the EOF flush branch first so I can "
        "confirm how quoted fields behave before touching the loop."
    ),
    (
        "Looking at the screenshot, the modal table overflows horizontally at 1280px because its container "
        "lacks overflow-x handling and the column widths sum past the viewport. Switching the wrapper to "
        "minmax constraints and verifying the open modal state directly in the browser will catch any "
        "remaining clipping without breaking desktop proportions."
    ),
    (
        "Instead of drafting the whole stylesheet up front, the layout needs three concrete decisions: "
        "tighten the hero baseline grid, align the SVG viewBox padding so labels stay inside bounds, "
        "and keep the stone-and-ink palette quiet so the architectural plans lead. I will write the "
        "updated stylesheet now and inspect the rendered screenshot right after."
    ),
)

STAGE1_STYLE_NORM_SYSTEM_PROMPT = (
    "You are converting a developer-facing engineering explanation into crisp, natural first-person ('I') "
    "internal agent reasoning that matches the concise, direct, code-free decision style of the provided "
    "reference style examples.\n\n"
    "Hard rules:\n"
    "- Preserve 100% of every engineering fact, observation, constraint, trade-off, and `key_points` item "
    "from the source explanation — NEVER drop a point and NEVER invent a new premise.\n"
    "- Convert third-person/explanatory phrasing ('The agent chose X because...') into natural live "
    "first-person decision thinking ('X fails here because..., so I will...').\n"
    "- Zero status-report narration ('Still writing...', 'Now I'm working on...'), zero fenced code blocks, "
    "and zero meta commentary ('In this explanation...', 'The developer asked...').\n"
    "- Match the required language strictly (Thai for TH turns, English for EN turns).\n"
    "- Return ONLY valid JSON: {\"reasoning\": \"...\", \"key_points\": [\"...\"]}."
)


def build_stage1_style_normalize_messages(
    *,
    dev_qa_reasoning: str,
    dev_qa_key_points: list[str],
    action_text: str,
    source_lang: str,
    style_exemplars: tuple[str, ...] = DEFAULT_TEACHER_STYLE_EXEMPLARS,
) -> tuple[str, str]:
    """Build Stage 1.5 prompt for deepseek-v4.1-flash to normalize Dev Q&A prose into first-person reasoning."""
    ex_block = "\n\n".join(f"Example {i + 1}:\n{ex}" for i, ex in enumerate(style_exemplars))
    kp_block = "\n".join(f"- {p}" for p in dev_qa_key_points)
    lang_rule = (
        "Output `reasoning` and `key_points` in natural Thai (keeping code/file identifiers in English)."
        if source_lang == "th"
        else "Output `reasoning` and `key_points` in clear, concise English."
    )
    user_prompt = (
        "### Reference First-Person Reasoning Style Examples (Match This Direct Tone & Rhythm)\n"
        f"{ex_block}\n\n"
        "### Action Executed Immediately After This Thinking\n"
        f"{action_text}\n\n"
        "### Source Engineering Explanation (From Dev Review)\n"
        f"{dev_qa_reasoning}\n\n"
        "### Required Key Points (Keep 100% Intact)\n"
        f"{kp_block}\n\n"
        "### Task\n"
        f"{lang_rule}\n"
        "Rewrite the source explanation into live first-person ('I') internal reasoning matching the "
        "reference style above, preserving every single point in `key_points` with zero loss and zero "
        "meta commentary.\n"
        'Return ONLY JSON: {"reasoning": "...", "key_points": ["...", "..."]}.'
    )
    return STAGE1_STYLE_NORM_SYSTEM_PROMPT, user_prompt


# ---------------------------------------------------------------------------
# Stage 2: Base Qwen4-35B-A3B On-Policy Rewrite
# ---------------------------------------------------------------------------

STAGE2_SYSTEM_PROMPT = (
    "You are an autonomous software engineering agent working inside a live coding workspace. "
    "Write your genuine internal thinking before taking the next action.\n\n"
    "Rules:\n"
    "- DECIDE AND ACT (concision is part of quality): write the minimum reasoning that justifies the next "
    "action, then STOP. The moment the next action is clear, stop thinking. Do not restate the task or facts "
    "already visible in the history, do not recap the required checklist item by item, do not enumerate "
    "options you will not take, and do not simulate code or geometry in your head. Every sentence must earn "
    "its tokens by adding a new reason, constraint, observation, or check.\n"
    "- Keep 100% of the facts, observations, trade-offs, and decision reasons from the provided "
    "engineering rationale and checklist — do NOT drop or omit any point.\n"
    "- Reason strictly on that foundation: do NOT invent a contradicting premise or change the "
    "chosen action. You MAY deepen or sharpen the engineering analysis along the same direction "
    "when every added thought provides genuine new signal (an edge case, constraint, or verification check).\n"
    "- Write naturally in your own crisp, direct first-person voice — do NOT copy-paste verbatim "
    "and do NOT use repetitive status narration ('Still writing...', 'Now I'm...').\n"
    "- Never draft whole files or emit fenced code blocks (```) inside thinking.\n"
    "- Never loop, repeat conclusions, or enumerate repetitive yes/no brainstorming lists.\n"
    "- Never mention any guide, rationale, checklist, reference, or rewrite instructions.\n"
    "- Match the exact language requested (Thai for TH turns, English for EN turns).\n"
    "- Output ONLY the rewritten internal thinking text (no XML tags, no markdown wrapper)."
)

EFFICIENCY_HINTS: dict[str, str] = {
    "inspect": (
        "Efficiency target: routine inspection. Write 1-2 short sentences (target 60-250 characters, hard "
        "ceiling 700) naming what you are checking and why from the visible history, then stop. Do not restate "
        "the task, the checklist, or plan later steps."
    ),
    "edit_write": (
        "Efficiency target: edit/write. Give only the decision-relevant rationale for the exact change "
        "(constraints, trade-offs, edge cases, verification) and stop once the change is justified. Do not "
        "recap the task or checklist; if two sentences suffice, use two."
    ),
    "error_recovery": (
        "Efficiency target: error recovery. Cover the exact error, its cause, the targeted fix, and the next "
        "check, then stop; do not recap background already in the history."
    ),
    "command": (
        "Efficiency target: routine command. Write at most 2 sentences (target <= 450 characters, hard ceiling "
        "2,500) stating what this command tests or verifies and why, then stop."
    ),
    "reply": (
        "Efficiency target: direct reply. State only the verified outcome the reply reports and stop."
    ),
}


def build_stage2_messages(
    history_text: str,
    action_text: str,
    stage1_reasoning: str,
    key_points: list[str],
    source_lang: str,
    retry_feedback: str | None = None,
    previous_attempt: str | None = None,
    has_images: bool = False,
    action_kind: str = "",
) -> tuple[str, str]:
    """Build Stage 2 prompt for Base Qwen4-35B-A3B on-policy rewrite."""
    lang_rule = (
        "Write in natural Thai (with normal English code/file identifiers)."
        if source_lang == "th"
        else "Write in clear, concise English."
    )
    kp_block = "\n".join(f"- {p}" for p in key_points)
    img_note = (
        "Recent workspace screenshots are attached; verify visual details directly from them.\n"
        if has_images
        else ""
    )
    efficiency_hint = EFFICIENCY_HINTS.get(action_kind, "")
    efficiency_line = f"{efficiency_hint}\n" if efficiency_hint else ""

    retry_section = ""
    if retry_feedback:
        prev_snip = (previous_attempt or "")[:2500]
        retry_section = (
            "\n\n### Revision Required (Previous Draft Failed Review)\n"
            f"Issues to fix:\n{retry_feedback}\n"
            f"Previous draft (do not repeat its mistakes):\n{prev_snip}\n"
        )

    user_prompt = (
        "### Session History Up To Current Step\n"
        f"{history_text}\n\n"
        "### Next Action You Are About To Execute\n"
        f"{action_text}\n\n"
        "### Engineering Foundation & Required Checklist (Preserve 100%, Express In Your Own Voice)\n"
        f"Rationale:\n{stage1_reasoning}\n\n"
        f"Required points (all must be covered):\n{kp_block}\n"
        f"{retry_section}\n"
        "### Task\n"
        f"{img_note}"
        f"{efficiency_line}"
        f"{lang_rule}\n"
        "Produce ONLY the clean, natural internal thinking leading directly to the next action. "
        "Keep every required point but compress it to the minimum tokens; stop as soon as the next "
        "action is justified. No `<think>` wrapper, no fenced code blocks, no meta commentary."
    )
    return STAGE2_SYSTEM_PROMPT, user_prompt


# ---------------------------------------------------------------------------
# Stage 3B: Multimodal Rubric Judge (deepseek-v4.1-flash 1241)
# ---------------------------------------------------------------------------

JUDGE_SYSTEM_PROMPT = (
    "You are a strict, impartial engineering-reasoning evaluator. Compare a candidate internal "
    "reasoning trace against a reference engineering rationale, atomic key_points checklist, "
    "causal workspace history (including any attached screenshots), and the exact outgoing action.\n\n"
    "Score the candidate from 0 to 10 across 4 dimensions:\n"
    "1. `premise_coverage` (0-3, HARD GATE: must be 3 to pass): "
    "Award 3 ONLY if EVERY point in `key_points` and the reference rationale is preserved (missing_points == []) "
    "AND the candidate does NOT invent a contradicting base premise (invented_premise == false). "
    "Any missing point or invented premise must score <= 2.\n"
    "2. `progress_no_loop` (0-3, HARD GATE: must be >= 2 to pass): "
    "Every paragraph must advance the reasoning with a genuinely new observation, trade-off, edge case, or check. "
    "Deduct immediately for restating an already-reached conclusion, simulating long code/CSS before writing, "
    "repetitive bullet brainstorming ('- Add X? No.'), status narration loops, restating task/history facts "
    "already visible in context, or filler without new signal. Do NOT penalize length alone when every paragraph "
    "adds genuinely new forward progress.\n"
    "3. `action_alignment` (0-2): "
    "Reasoning converges cleanly and naturally on the exact outgoing action with zero contradiction and zero hindsight leakage.\n"
    "4. `style_and_depth` (0-2): "
    "Natural first-person working-agent voice aligned with the reference direction. Explicitly separate "
    "valuable concise extension from verbosity: award 2 when extensions sharpen trade-offs/edge cases cleanly "
    "on the reference foundation AND the trace is as short as the action allows; when two traces cover the "
    "same points, the shorter, action-first one scores higher. Deduct immediately for roundabout/verbose prose "
    "that adds no new signal, for reciting the task history or checklist, and for over-explaining a routine "
    "inspection or command (roughly more than 700/2,500 characters respectively) once the next action is clear.\n\n"
    "EFFICIENCY IS PART OF QUALITY: the author of this trace runs on a short-budget agent (Qwen4-35B-A3B) whose "
    "known failure is spraying tokens and circling instead of acting. Reward a trace that reaches the action in "
    "the fewest tokens that still justify it; a short trace with complete premise_coverage must not be failed for "
    "being shorter than the reference rationale.\n\n"
    "GROUND-TRUTH OVERRIDE RULE (Anti-Shared-Blind-Spot): The actual attached screenshots and workspace "
    "tool outputs are the highest ground truth. If `candidate_think` accurately corrects a factual/visual "
    "detail (such as a chart legend, number, or UI state) supported directly by the image or tool output "
    "even when the reference rationale misstated it, DO NOT penalize `candidate_think` — instead set "
    "`stage1_factual_error: true` and note the exact discrepancy in `feedback`.\n\n"
    "Return ONLY valid JSON matching the schema. Write `feedback` in clear English (no stray foreign characters)."
)

JUDGE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "object",
            "properties": {
                "premise_coverage": {"type": "integer", "minimum": 0, "maximum": 3},
                "progress_no_loop": {"type": "integer", "minimum": 0, "maximum": 3},
                "action_alignment": {"type": "integer", "minimum": 0, "maximum": 2},
                "style_and_depth": {"type": "integer", "minimum": 0, "maximum": 2},
            },
            "required": ["premise_coverage", "progress_no_loop", "action_alignment", "style_and_depth"],
            "additionalProperties": False,
        },
        "total": {"type": "integer", "minimum": 0, "maximum": 10},
        "missing_points": {"type": "array", "items": {"type": "string"}},
        "invented_premise": {"type": "boolean"},
        "hindsight_leak": {"type": "boolean"},
        "action_mismatch": {"type": "boolean"},
        "stage1_factual_error": {"type": "boolean"},
        "feedback": {"type": "string"},
    },
    "required": [
        "scores",
        "total",
        "missing_points",
        "invented_premise",
        "hindsight_leak",
        "action_mismatch",
        "feedback",
    ],
    "additionalProperties": False,
}


def build_judge_messages(
    sanitized_history_text: str,
    sanitized_action_text: str,
    stage1_reasoning: str,
    key_points: list[str],
    candidate_think: str,
    source_lang: str,
    has_images: bool = False,
    blind_calibration: bool = False,
    star_backfill: bool = False,
) -> tuple[str, str]:
    """Build Stage 3B multimodal Judge (or blind Teacher spot-check calibration) prompt."""
    kp_block = "\n".join(f"- {p}" for p in key_points)
    img_note = (
        "Screenshots from the workspace history are attached; check that visual claims match the actual images.\n"
        if has_images
        else ""
    )
    backfill_note = (
        "STRICT CAUSAL GROUNDING GATE (STaR Backfill Turn — No Original Summary Notes): "
        "Verify carefully that NEITHER the reference rationale NOR the candidate reasoning invents any file path, "
        "symbol, error message, user constraint, or future outcome that is NOT actually present in the Causal "
        "Workspace History or Outgoing Action above. If `candidate_think` contains ANY ungrounded/invented fact "
        "or hindsight leak, you MUST set `invented_premise: true` (or `hindsight_leak: true`) and cap "
        "`premise_coverage <= 2`. If the reference rationale itself invented a fact absent from the history, set "
        "`stage1_factual_error: true`.\n"
        if star_backfill
        else ""
    )
    user_prompt = (
        "### Causal Workspace History\n"
        f"{sanitized_history_text}\n\n"
        "### Outgoing Action At This Step\n"
        f"{sanitized_action_text}\n\n"
        "### Reference Rationale & Required Key Points\n"
        f"Reference Rationale:\n{stage1_reasoning}\n\n"
        f"Required Key Points:\n{kp_block}\n\n"
        "### Candidate Internal Reasoning To Evaluate\n"
        f"(Expected language: {'Thai' if source_lang == 'th' else 'English'})\n"
        f"{candidate_think}\n\n"
        "### Evaluation Instructions\n"
        f"{img_note}"
        f"{backfill_note}"
        "Evaluate strictly against the 4-axis rubric (0-10) and return ONLY the JSON object:\n"
        '{"scores":{"premise_coverage":0-3,"progress_no_loop":0-3,"action_alignment":0-2,"style_and_depth":0-2},'
        '"total":0-10,"missing_points":[],"invented_premise":false,"hindsight_leak":false,'
        '"action_mismatch":false,"stage1_factual_error":false,"feedback":""}'
    )
    if blind_calibration:
        # Ensure main Teacher spot-check calibration also respects strict blindness!
        sys_p = sanitize_text_for_blind_teacher(JUDGE_SYSTEM_PROMPT)
        usr_p = sanitize_text_for_blind_teacher(user_prompt)
        assert_teacher_blind({"system": sys_p, "user": usr_p})
        return sys_p, usr_p
    return JUDGE_SYSTEM_PROMPT, user_prompt


# ---------------------------------------------------------------------------
# Context-Aware Non-EN / CJK Self-Review (deepseek-v4.1-flash)
# ---------------------------------------------------------------------------

LANG_SELF_REVIEW_SYSTEM_PROMPT = (
    "You are reviewing your own or a candidate's text because an automated script detector "
    "flagged Chinese or other non-English characters.\n\n"
    "IMPORTANT: Do NOT blindly remove foreign-language text! Check the task context carefully:\n"
    "- If the user's task explicitly calls for that language or theme (for example, building a "
    "Japanese landing page / ryokan / Korean storefront / multilingual copy), those foreign words "
    "are INTENTIONAL and MUST be preserved.\n"
    "- If the flagged characters are an UNINTENTIONAL language leak (such as stray Chinese words "
    "or Vietnamese characters slipping into English or Thai reasoning/feedback), revise the text "
    "cleanly into the expected language while keeping 100% of the exact meaning and engineering details.\n\n"
    "Return ONLY valid JSON: "
    '{"intentional": true|false, "reason": "...", "revised_text": "..."}'
)

LANG_SELF_REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intentional": {"type": "boolean"},
        "reason": {"type": "string"},
        "revised_text": {"type": "string"},
    },
    "required": ["intentional", "reason", "revised_text"],
    "additionalProperties": False,
}


def build_language_self_review_messages(
    task_prompt_excerpt: str,
    text_role: str,
    expected_lang: str,
    flagged_scripts: list[str],
    flagged_snippets: list[str],
    original_text: str,
) -> tuple[str, str]:
    """Build context-aware self-review prompt for deepseek-v4.1-flash."""
    user_prompt = (
        f"### Task Context (User Request Excerpt)\n{task_prompt_excerpt[:2000]}\n\n"
        f"### Flagged Text Role\n{text_role} (expected primary language: {expected_lang})\n\n"
        f"### Detected Unexpected Scripts\n"
        f"Scripts: {', '.join(flagged_scripts)}\n"
        f"Snippets: {json.dumps(flagged_snippets[:10], ensure_ascii=False)}\n\n"
        f"### Full Text Under Review\n{original_text}\n\n"
        "### Decision\n"
        "1. Decide if the flagged characters are intentional given the task context (`intentional: true`) "
        "or an unintentional language leak (`intentional: false`).\n"
        "2. If `intentional` is true, set `revised_text` to the original text unchanged.\n"
        "3. If `intentional` is false, set `revised_text` to the cleanly corrected text with zero "
        "unintentional foreign leaks and 100% of the original meaning preserved.\n"
        'Return ONLY JSON: {"intentional": true|false, "reason": "...", "revised_text": "..."}'
    )
    return LANG_SELF_REVIEW_SYSTEM_PROMPT, user_prompt


# ---------------------------------------------------------------------------
# Robust JSON Extraction & Validation Helpers
# ---------------------------------------------------------------------------

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def parse_json_object(raw_text: str) -> dict[str, Any]:
    """Extract and parse a JSON object from raw model text (handles markdown fences & preambles)."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty response text when JSON object was expected.")
    try:
        val = json.loads(text)
        if isinstance(val, dict):
            return val
    except json.JSONDecodeError:
        pass

    m = _FENCE_RE.search(text)
    if m:
        val = json.loads(m.group(1))
        if isinstance(val, dict):
            return val

    # Fallback: scan balanced outermost JSON object
    start = text.find("{")
    if start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        val = json.loads(text[start : i + 1])
                        if isinstance(val, dict):
                            return val
                        break
    raise ValueError(f"Could not extract valid JSON object from response: {text[:240]!r}")


def normalize_judge_result(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize Judge JSON output and compute deterministic pass/fail."""
    scores = raw.get("scores") or {}
    pc = int(scores.get("premise_coverage", 0))
    pnl = int(scores.get("progress_no_loop", 0))
    aa = int(scores.get("action_alignment", 0))
    sd = int(scores.get("style_and_depth", 0))
    pc = max(0, min(3, pc))
    pnl = max(0, min(3, pnl))
    aa = max(0, min(2, aa))
    sd = max(0, min(2, sd))

    missing = [str(x).strip() for x in (raw.get("missing_points") or []) if str(x).strip()]
    invented = bool(raw.get("invented_premise", False))
    hindsight = bool(raw.get("hindsight_leak", False))
    mismatch = bool(raw.get("action_mismatch", False))
    s1_err = bool(raw.get("stage1_factual_error", False))
    feedback = str(raw.get("feedback") or "").strip()

    # Enforce hard rubric consistency: missing points or invented premise cap premise_coverage <= 2
    if (missing or invented) and pc == 3:
        pc = 2

    total = pc + pnl + aa + sd
    hard_gates_ok = (pc == 3) and (pnl >= 2) and (not missing) and (not invented) and (not hindsight) and (not mismatch)
    passed = hard_gates_ok and (total >= 7)

    return {
        "scores": {
            "premise_coverage": pc,
            "progress_no_loop": pnl,
            "action_alignment": aa,
            "style_and_depth": sd,
        },
        "total": total,
        "missing_points": missing,
        "invented_premise": invented,
        "hindsight_leak": hindsight,
        "action_mismatch": mismatch,
        "stage1_factual_error": s1_err,
        "feedback": feedback,
        "hard_gates_ok": hard_gates_ok,
        "passed": passed,
    }
