import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
import yaml
import zstandard as zstd

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "configs" / "filter_rules.yaml"
SCRIPT_PATH = REPO_ROOT / "scripts" / "02_redact_normalize.py"


def load_norm_module():
    spec = importlib.util.spec_from_file_location("redact_normalize", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None, f"Missing {SCRIPT_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_rules():
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def test_secret_and_personal_path_redaction():
    mod = load_norm_module()
    raw = (
        "Keys: sk-proj-abc1234567890xyz ghp_1234567890abcdefghij123456 "
        "gho_9876543210abcdefghij987654 AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234 "
        "hf_abcdefghijklmnopqrstuvwxyz1234 xoxb-1234567890-abcdef123456 "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig\n"
        r"Paths: C:\Users\alice\Documents\secret.txt "
        r"/Users/bob/projects/app.py D:\Github\MinosFT\scripts\run.py"
    )
    cleaned, hits = mod.redact_text(raw)
    assert hits >= 10
    for leaked in (
        "sk-proj-abc1234567890xyz",
        "ghp_1234567890abcdefghij123456",
        "gho_9876543210abcdefghij987654",
        "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234",
        "hf_abcdefghijklmnopqrstuvwxyz1234",
        "xoxb-1234567890-abcdef123456",
        "eyJhbGciOiJIUzI1NiJ9.payload.sig",
        "alice",
        "bob",
        r"C:\Users",
        "/Users/bob",
        r"D:\Github",
    ):
        assert leaked not in cleaned
    assert "<WORKSPACE>/Documents/secret.txt" in cleaned
    assert "<WORKSPACE>/projects/app.py" in cleaned
    assert "<REPO>/MinosFT/scripts/run.py" in cleaned
    assert "[REDACTED]" in cleaned

    # Regression: adjacent paths separated by literal \r\n in JSON strings must both be redacted
    adj = r'C:\Users\alice\first.py\r\nC:\Users\alice\second.py'
    adj_clean, adj_hits = mod.redact_text(adj)
    assert adj_hits >= 2
    assert "alice" not in adj_clean
    assert r"C:\Users" not in adj_clean
    assert "<WORKSPACE>/first.py" in adj_clean
    assert "<WORKSPACE>/second.py" in adj_clean

    # Regression: bare OS username token is also redacted to <USER>
    local_user = Path.home().name
    if len(local_user) >= 3:
        bare_clean, bare_hits = mod.redact_text(f"grep {local_user} in logs")
        assert bare_hits >= 1
        assert local_user.lower() not in bare_clean.lower()
        assert "<USER>" in bare_clean


# Fake values are assembled at runtime so secret scanners do not flag this file
_BODY = "Ab3dEf6hIj9kLmN2pQrS5tUvWx8z"
FAKE_CREDENTIALS = {
    "github_fine_grained": "github_" + "pat_11" + _BODY + "_" + _BODY,
    "github_server": "gh" + "s_" + _BODY,
    "aws_key_id": "AK" + "IA" + "Z7Q2M4N6P8R3T5V9",
    "jwt": "ey" + "JhbGciOiJIUzI1NiJ9" + ".ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0" + "." + _BODY,
    "slack_user": "xo" + "xp-123456789012-" + _BODY,
    "gitlab": "gl" + "pat-" + _BODY,
    "npm": "np" + "m_" + (_BODY * 2)[:36],
    "stripe": "sk" + "_live_" + _BODY,
    "google_oauth": "ya" + "29." + _BODY,
}


@pytest.mark.parametrize("name", FAKE_CREDENTIALS)
@pytest.mark.parametrize("prefix", ["key: ", r"first line\n", '"'])
def test_redacts_credential_formats(name, prefix):
    mod = load_norm_module()
    secret = FAKE_CREDENTIALS[name]
    cleaned, hits = mod.redact_text(f'{prefix}{secret}" tail')
    assert secret[-12:] not in cleaned
    assert cleaned.endswith('" tail')
    assert hits >= 1


def test_redacts_known_prefix_after_escaped_newline():
    mod = load_norm_module()
    for secret in ("gh" + "p_" + _BODY, "h" + "f_" + _BODY, "s" + "k-" + _BODY, "AI" + "za" + _BODY):
        assert secret not in mod.redact_text("line\\n" + secret)[0]


@pytest.mark.parametrize("newline", ["\n", r"\n"])
def test_redacts_private_key_block_only(newline):
    mod = load_norm_module()
    label = "PRIVATE " + "KEY-----"
    block = newline.join(["-----BEGIN RSA " + label, "MIIE" + _BODY * 2, "Zz9=", "-----END RSA " + label])
    cleaned, _ = mod.redact_text(f"before{newline}{block}{newline}after")
    assert cleaned == f"before{newline}[REDACTED]{newline}after"
    # Prose that only mentions the header keeps its text
    assert mod.redact_text("Look for -----BEGIN " + label + " in the repo")[0].endswith("in the repo")


def test_redacts_named_assignments_url_passwords_and_personal_email():
    mod = load_norm_module()
    cases = {
        f'HOSTING_API_TOKEN = "{_BODY}"': 'HOSTING_API_TOKEN = "[REDACTED]"',
        f'{{\\"SERVICE_API_KEY\\": \\"{_BODY}\\"}}': '{\\"SERVICE_API_KEY\\": \\"[REDACTED]\\"}',
        f"http://127.0.0.1:9036/?token={_BODY}&x=1": "http://127.0.0.1:9036/?token=[REDACTED]&x=1",
        "postgres://app:s3cretpw@db:5432/x": "postgres://app:[REDACTED]@db:5432/x",
        "mail someone.name+x@gmail.com now": "mail <EMAIL> now",
    }
    for raw, expected in cases.items():
        assert mod.redact_text(raw)[0] == expected


@pytest.mark.parametrize("raw, secret", [
    ("ssh -L 8888:node:8888 user@hpc.example.edu", "user@hpc.example.edu"),
    ("scp script.py alice.smith@cluster.cse.example.ac.th:/tmp/", "alice.smith@cluster.cse.example.ac.th"),
    ("mail ops@lab.research.go.th now", "ops@lab.research.go.th"),
])
def test_redacts_institutional_email_and_ssh_login(raw, secret):
    mod = load_norm_module()
    cleaned, hits = mod.redact_text(raw)
    assert hits >= 1
    assert secret not in cleaned
    assert "<EMAIL>" in cleaned


def test_redaction_leaves_ordinary_code_unchanged():
    mod = load_norm_module()
    for code in (
        "token = get_token()",
        "api_key = os.environ['SERVICE_API_KEY']",
        "max_tokens=16384, token_count: 1234567",
        "secret = settings.auth.current_session_secret",
        "git@github.com:Slow-Inc/MinosFT.git",
        "task-1234567890abcdef",
        "Co-Authored-By: Claude <noreply@anthropic.com>",
        "http://localhost:3000/a@b",
    ):
        assert mod.redact_text(code) == (code, 0)


def test_sanitize_cleans_exported_file_and_keeps_arguments_valid_json(tmp_path: Path):
    mod = load_norm_module()
    secret = FAKE_CREDENTIALS["github_fine_grained"]
    call = {
        "id": "c1",
        "type": "function",
        "function": {"name": "write", "arguments": json.dumps({"env": f'TOKEN="{secret}"\n'})},
    }
    record = {
        "messages": [
            {"role": "user", "content": f"use {secret}"},
            {"role": "assistant", "content": "", "reasoning_content": secret, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "c1", "content": secret},
        ],
        "metadata": {"source": "codex", "model": "gpt-6-sol"},
    }
    src = tmp_path / "remote_x_normalized.jsonl.zst"
    src.write_bytes(zstd.ZstdCompressor().compress((json.dumps(record) + "\n").encode()))
    before = src.read_bytes()
    out = tmp_path / "clean.jsonl"

    assert mod.main(["--sanitize", str(src), "--out", str(out)]) == 0

    text = out.read_text(encoding="utf-8")
    assert secret not in text
    clean = json.loads(text)
    assert json.loads(clean["messages"][1]["tool_calls"][0]["function"]["arguments"]) == {"env": 'TOKEN="[REDACTED]"\n'}
    assert clean["metadata"] == record["metadata"]
    assert src.read_bytes() == before


@pytest.mark.parametrize(
    "raw",
    [
        "AWS_SECRET_ACCESS_KEY=" + _BODY + "/" + _BODY[:11],
        '{"SecretAccessKey": "' + _BODY + '"}',
        "SECRET_KEY=" + _BODY,
        "PRIVATE_KEY=0x" + "3f9a" * 12 + _BODY,
        "tool --token " + _BODY,
        'tool --api-key "' + _BODY + '"',
        'MAIL_API_KEY="SG.' + _BODY[:22] + "." + _BODY + '"',
        "BOT_TOKEN=" + _BODY[:24] + ".Gh3kLm." + _BODY,
        "CHAT_BOT_TOKEN=1234567890:" + _BODY,
        'api_token: str = "' + _BODY + '"',
        r'{"a":"API_TOKEN\u003d' + _BODY + '"}',
        r'{"a":"\u003cgh' + "p_" + _BODY + r'\u003e"}',
        "xo" + "xc-123456789012-" + _BODY,
        "xa" + "pp-1-A012345-1234567890-" + _BODY,
        "ya" + "29.c.b0" + _BODY,
        "1/" + "/0g" + _BODY,
        "gh" + "s_123456_ey" + "JhbGciOiJI.ey" + "JzdWIiOiIx." + _BODY,
    ],
)
def test_redacts_reviewed_credential_forms(raw):
    cleaned, hits = load_norm_module().redact_text(raw)
    assert _BODY[-8:] not in cleaned and _BODY[:8] not in cleaned
    assert hits >= 1


def test_redacts_forms_found_in_the_regenerated_dataset():
    mod = load_norm_module()
    jwt_head = "ey" + "JhbGciOiJIUzI1NiJ9"
    assert mod.redact_text(f"TOKEN_VALUE='{_BODY}'")[0] == "TOKEN_VALUE='[REDACTED]'"
    assert mod.redact_text(f"&jwt={jwt_head}.{jwt_head}")[0] == "&jwt=[REDACTED]"
    assert mod.redact_text(r"(mailto:some.one\\r\\n@gmail.com)")[0] == "(mailto:<EMAIL>)"
    assert mod.redact_text("Authorization: Bearer " + _BODY)[0] == "Authorization: Bearer [REDACTED]"
    prose = "Use Bearer authentication. A missing Bearer token returns 401."
    assert mod.redact_text(prose) == (prose, 0)


def test_redacts_escaped_email_and_url_password_without_username():
    mod = load_norm_module()
    assert mod.redact_text(r"X \u003csome.one@gmail.com\u003e")[0] == r"X \u003c<EMAIL>\u003e"
    assert mod.redact_text("redis://:s3cretpw9@cache:6379/0")[0] == "redis://:[REDACTED]@cache:6379/0"
    url = "http://localhost:5173?email=a@b.example"
    assert mod.redact_text(url) == (url, 0)


_KEY_LABEL = "PRIVATE " + "KEY"
_KEY_BODY = "MIIE" + _BODY * 2


@pytest.mark.parametrize(
    "block",
    [
        f"     1\t-----BEGIN RSA {_KEY_LABEL}-----\n     2\t{_KEY_BODY}\n     3\t{_KEY_BODY}\n     4\t-----END RSA {_KEY_LABEL}-----",
        f"1→-----BEGIN {_KEY_LABEL}-----\n2→{_KEY_BODY}\n3→{_KEY_BODY}",
        f"-----BEGIN RSA {_KEY_LABEL}-----\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,AB12\n\n{_KEY_BODY}\n-----END RSA {_KEY_LABEL}-----",
        f"-----BEGIN RSA {_KEY_LABEL}-----\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,AB12\n\n{_KEY_BODY}",
        f"-----BEGIN PGP {_KEY_LABEL} BLOCK-----\n\n{_KEY_BODY}\n=aB3d\n-----END PGP {_KEY_LABEL} BLOCK-----",
    ],
)
def test_redacts_private_key_as_printed_by_tools(block):
    cleaned, _ = load_norm_module().redact_text(f"before\n{block}\nafter text")
    assert _BODY[:8] not in cleaned
    assert cleaned.startswith("before\n") and cleaned.endswith("\nafter text")


def test_private_key_markers_in_code_keep_the_code():
    code = f'if "-----BEGIN {_KEY_LABEL}-----" in s and "-----END {_KEY_LABEL}-----" in s: return True'
    assert load_norm_module().redact_text(code) == (code, 0)


def _arguments(mod, args):
    entry = mod._build_tool_call_entry("c1", "run", args, mod.new_manifest_stats())
    return json.loads(entry["function"]["arguments"])


@pytest.mark.parametrize("as_json_string", [False, True])
def test_tool_arguments_redact_named_fields_and_keys(as_json_string):
    mod = load_norm_module()
    args = {
        "env": {"HOSTING_API_TOKEN": _BODY, "MODE": "fast"},
        "files": {"C:\\Users\\bob\\proj\\a.py": "x", "gh" + "p_" + _BODY: 1, "gh" + "p_" + _BODY[::-1]: 2},
        "max_tokens": 4096,
    }
    clean = _arguments(mod, json.dumps(args) if as_json_string else args)
    assert clean["env"] == {"HOSTING_API_TOKEN": "[REDACTED]", "MODE": "fast"}
    assert clean["files"]["<WORKSPACE>/proj/a.py"] == "x"
    assert sorted(v for v in clean["files"].values() if v != "x") == [1, 2]
    assert _BODY not in json.dumps(clean) and _BODY[::-1] not in json.dumps(clean)
    assert clean["max_tokens"] == 4096


@pytest.mark.parametrize(
    "command, expected",
    [
        ('cd "/home/bob" && ls', 'cd "<WORKSPACE>" && ls'),
        ("cd /home/bob\nls\necho hi", "cd <WORKSPACE>\nls\necho hi"),
        ("cd D:\\Github\\MinosFT\nnpm test", "cd <REPO>/MinosFT\nnpm test"),
    ],
)
def test_json_string_arguments_keep_the_whole_command(command, expected):
    mod = load_norm_module()
    assert _arguments(mod, json.dumps({"command": command})) == {"command": expected}


def test_escaped_posix_home_path_stops_at_backslash():
    assert load_norm_module().redact_text(r"cd /home/bob\nls")[0] == r"cd <WORKSPACE>\nls"


def test_sanitize_failure_keeps_previous_output_and_lone_surrogates_are_replaced(tmp_path: Path):
    mod = load_norm_module()
    ok = json.dumps({"messages": [{"role": "user", "content": "bad \ud83d end"}], "metadata": {}})
    src, out = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    src.write_text(ok + "\n", encoding="utf-8")
    assert mod.main(["--sanitize", str(src), "--out", str(out)]) == 0
    good = out.read_bytes()
    assert json.loads(good)["messages"][0]["content"] == "bad ? end"

    src.write_text(ok + '\n{"messages": [', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        mod.main(["--sanitize", str(src), "--out", str(out)])
    assert out.read_bytes() == good


def test_antigravity_generic_tool_pairing_and_orphan_suppression(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()

    # 1. Antigravity GENERIC + ERROR_MESSAGE tool results pair FIFO with PLANNER_RESPONSE tool_calls
    ag_fp = tmp_path / "transcript_full.jsonl"
    ag_records = [
        {"type": "SYSTEM_MESSAGE", "content": "System boot"},
        {"type": "USER_INPUT", "content": "Check file and run tests"},
        {
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-medium",
            "thinking": "Read file and run tests in parallel.",
            "tool_calls": [
                {"name": "read_file", "arguments": {"Path": "a.py"}},
                {"name": "run_command", "arguments": {"CommandLine": "pytest"}},
            ],
        },
        {"type": "GENERIC", "content": "print('hello')"},
        {"type": "ERROR_MESSAGE", "error": "AssertionError: failed"},
        {
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-medium",
            "thinking": "Observed error, reporting fix.",
            "response": "Fixed the assertion.",
            "tool_calls": [],
        },
    ]
    ag_fp.write_text("\n".join(json.dumps(r) for r in ag_records), encoding="utf-8")
    ag_stats = mod.new_manifest_stats()
    ag_out = mod.normalize_antigravity_file(ag_fp, rules, ag_stats)
    assert len(ag_out) == 1
    tool_msgs = [m for m in ag_out[0]["messages"] if m["role"] == "tool"]
    asst_calls = [tc["id"] for m in ag_out[0]["messages"] if m["role"] == "assistant" for tc in (m.get("tool_calls") or [])]
    assert len(tool_msgs) == 2
    assert [m["tool_call_id"] for m in tool_msgs] == asst_calls
    assert ag_out[0]["metadata"]["has_recovery"] is True

    # 2. Antigravity file with 0 user turns (SYSTEM_MESSAGE-only) is skipped
    sys_only = tmp_path / "sys_only.jsonl"
    sys_only.write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                {"type": "SYSTEM_MESSAGE", "content": "Swarm wakeup"},
                {"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium", "response": "Done", "tool_calls": []},
            ]
        ),
        encoding="utf-8",
    )
    assert mod.normalize_antigravity_file(sys_only, rules, mod.new_manifest_stats()) == []

    # 3. Claude orphan tool_result (parent assistant turn excluded model) MUST be dropped
    cl_fp = tmp_path / "claude_orphan.jsonl"
    cl_records = [
        {"type": "user", "message": {"content": "Run check"}},
        {
            "type": "assistant",
            "message": {
                "id": "m_excluded",
                "model": "<synthetic>",
                "content": [{"type": "tool_use", "id": "orphan_1", "name": "Bash", "input": {"command": "ls"}}],
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "orphan_1", "content": "should drop"}]},
        },
        {
            "type": "assistant",
            "message": {
                "id": "m_ok",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": "Done cleanly."}],
            },
        },
    ]
    cl_fp.write_text("\n".join(json.dumps(r) for r in cl_records), encoding="utf-8")
    cl_out = mod.normalize_claude_file(cl_fp, rules, mod.new_manifest_stats())
    assert len(cl_out) == 1
    assert [m for m in cl_out[0]["messages"] if m["role"] == "tool"] == []


def test_claude_streaming_dedup_by_message_id(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()
    fp = tmp_path / "claude_stream.jsonl"
    records = [
        {"type": "progress", "data": "noise"},
        {"type": "file-history-snapshot", "data": "noise"},
        {"type": "user", "message": {"content": "Inspect README and run tests."}},
        # Three streaming chunks sharing the exact same message.id
        {
            "type": "assistant",
            "message": {
                "id": "msg_001",
                "model": "claude-opus-5-5",
                "content": [{"type": "thinking", "thinking": "Read README and check status in parallel."}],
            },
        },
        {
            "type": "assistant",
            "message": {
                "id": "msg_001",
                "model": "claude-opus-5-5",
                "content": [
                    {"type": "thinking", "thinking": "Read README and check status in parallel."},
                    {"type": "tool_use", "id": "tc_1", "name": "Read", "input": {"file_path": "README.md"}},
                ],
            },
        },
        {
            "type": "assistant",
            "message": {
                "id": "msg_001",
                "model": "claude-opus-5-5",
                "content": [
                    {"type": "thinking", "thinking": "Read README and check status in parallel."},
                    {"type": "tool_use", "id": "tc_1", "name": "Read", "input": {"file_path": "README.md"}},
                    {"type": "tool_use", "id": "tc_2", "name": "Bash", "input": {"command": "pytest"}},
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "tc_1", "content": "# MinosFT"},
                    {"type": "tool_result", "tool_use_id": "tc_2", "is_error": True, "content": "AssertionError"},
                ]
            },
        },
        {
            "type": "assistant",
            "message": {
                "id": "msg_002",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": "Found the failure and patched it."}],
            },
        },
    ]
    fp.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")

    stats = mod.new_manifest_stats()
    out = mod.normalize_claude_file(fp, rules, stats)
    assert len(out) == 1
    rec = out[0]
    asst_msgs = [m for m in rec["messages"] if m["role"] == "assistant"]
    assert len(asst_msgs) == 2
    assert len(asst_msgs[0]["tool_calls"]) == 2
    assert rec["metadata"]["parallel_tool_calls"] >= 1
    assert rec["metadata"]["has_recovery"] is True
    assert stats["claude_deduped_chunks"] >= 2


def test_claude_one_block_per_record_keeps_thinking_text_and_parallel_calls(tmp_path: Path):
    """Real Claude Code logs write one content block per record under a shared message.id."""
    mod = load_norm_module()
    fp = tmp_path / "claude_split.jsonl"

    def assistant(block):
        return {"type": "assistant", "message": {"id": "msg_001", "model": "claude-opus-5-5", "content": [block]}}

    def result(call_id, text):
        return {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": call_id, "content": text}]},
        }

    records = [
        {"type": "user", "message": {"content": "Inspect README and run tests."}},
        assistant({"type": "thinking", "thinking": "Both calls are independent."}),
        assistant({"type": "text", "text": "Checking both now."}),
        assistant({"type": "tool_use", "id": "tc_1", "name": "Read", "input": {"file_path": "README.md"}}),
        # A result can land between two calls of the same message
        result("tc_1", "# MinosFT"),
        assistant({"type": "tool_use", "id": "tc_2", "name": "Bash", "input": {"command": "pytest"}}),
        result("tc_2", "9 passed"),
    ]
    fp.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")

    out = mod.normalize_claude_file(fp, load_rules(), mod.new_manifest_stats())

    assert len(out) == 1
    messages = out[0]["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "tool"]
    assert messages[1]["reasoning_content"] == "Both calls are independent."
    assert messages[1]["content"] == "Checking both now."
    assert [tc["id"] for tc in messages[1]["tool_calls"]] == ["tc_1", "tc_2"]
    assert [(m["tool_call_id"], m["content"]) for m in messages[2:]] == [("tc_1", "# MinosFT"), ("tc_2", "9 passed")]
    assert out[0]["metadata"]["parallel_tool_calls"] == 1


def test_model_allowlist_denylist_and_gemini4_tier_weights():
    mod = load_norm_module()
    rules = load_rules()

    w_neon = mod.get_model_weight("antigravity", "gemini-4-neon-medium", rules)
    w_helium = mod.get_model_weight("antigravity", "gemini-helium-high", rules)
    w_hydro = mod.get_model_weight("antigravity", "gemini-4-hydrogen-tiered-xhigh", rules)
    assert w_neon > w_helium > w_hydro > 0
    assert mod.get_model_weight("antigravity", "gemini-4-argon-high", rules) == w_neon

    assert mod.is_model_allowed("opencode", "deepseek-v4.1-flash", rules) is False
    assert mod.is_model_allowed("opencode", "glm-5.3-flash", rules) is False
    assert mod.is_model_allowed("opencode", "qwen3.8-27b-fp8", rules) is False
    assert mod.is_model_allowed("antigravity", "gemini-3-pro", rules) is False
    assert mod.is_model_allowed("antigravity", "<unknown>", rules) is False
    assert mod.is_model_allowed("claude", "<synthetic>", rules) is False


def test_thai_prose_source_policy(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()

    # 1. Antigravity (Gemini 4) Thai prose MUST be kept
    ag_fp = tmp_path / "transcript_full.jsonl"
    ag_records = [
        {"type": "USER_INPUT", "content": "สวัสดี ช่วยสรุปสถานะหน่อย"},
        {
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-medium",
            "thinking": "ตอบสั้นๆ",
            "response": "สวัสดีครับ ระบบพร้อมใช้งานแล้ว",
            "tool_calls": [],
        },
    ]
    ag_fp.write_text("\n".join(json.dumps(r) for r in ag_records), encoding="utf-8")
    ag_stats = mod.new_manifest_stats()
    ag_out = mod.normalize_antigravity_file(ag_fp, rules, ag_stats)
    assert len(ag_out) == 1
    assert ag_out[0]["metadata"]["has_thai_prose"] is True
    assert ag_out[0]["metadata"]["thinking_tier"] == "trivial"

    # 2. Claude Thai prose MUST be dropped, while English tool/technical turns are kept
    cl_fp = tmp_path / "claude_thai.jsonl"
    cl_records = [
        {"type": "user", "message": {"content": "Check repo and reply in Thai"}},
        {
            "type": "assistant",
            "message": {
                "id": "m_tool",
                "model": "claude-opus-5-5",
                "content": [
                    {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "git status"}},
                ],
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "clean"}]},
        },
        {
            "type": "assistant",
            "message": {
                "id": "m_thai",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": "เรียบร้อยแล้วครับ สถานะ repo สะอาด"}],
            },
        },
        {
            "type": "assistant",
            "message": {
                "id": "m_en",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": "Repository status is clean."}],
            },
        },
    ]
    cl_fp.write_text("\n".join(json.dumps(r) for r in cl_records), encoding="utf-8")
    cl_stats = mod.new_manifest_stats()
    cl_out = mod.normalize_claude_file(cl_fp, rules, cl_stats)
    assert len(cl_out) == 1
    asst_msgs = [m for m in cl_out[0]["messages"] if m["role"] == "assistant"]
    assert all("เรียบร้อย" not in (m.get("content") or "") for m in asst_msgs)
    assert any("Repository status is clean." in (m.get("content") or "") for m in asst_msgs)
    assert cl_out[0]["metadata"]["has_thai_prose"] is False
    assert cl_stats["dropped_thai_prose"]["claude"] == 1


def _write_antigravity(tmp_path: Path, records):
    fp = tmp_path / "transcript_full.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    return fp


def _select_model(name, request):
    return {
        "type": "USER_INPUT",
        "content": (
            f"<USER_REQUEST>\n{request}\n</USER_REQUEST>\n<USER_SETTINGS_CHANGE>\n"
            f"The user changed setting `Model Selection` from None to {name}. No need to comment on this change.\n"
            "</USER_SETTINGS_CHANGE>"
        ),
    }


def test_pre4_gemini_yields_only_standalone_prose(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()
    thai = "LoRA คือวิธีปรับโมเดลแบบประหยัด " * 10 + "จบ"
    english = "LoRA is a low-rank adapter. " * 10 + "End."
    fp = _write_antigravity(
        tmp_path,
        [
            _select_model("Gemini 3.8 Flash (High)", "อธิบาย LoRA หน่อย"),
            {"type": "PLANNER_RESPONSE", "thinking": "old model thinking", "content": thai},
            {"type": "USER_INPUT", "content": "Explain it in English"},
            {"type": "PLANNER_RESPONSE", "content": english},
            # Real logs hold 160+ injection-test probes with one-token answers
            {"type": "USER_INPUT", "content": "Reply with exactly the word PONG and nothing else."},
            {"type": "PLANNER_RESPONSE", "content": "AGY_BLOCK_9Q4"},
            # An answer built on tool output must not become a tool-free example
            {"type": "USER_INPUT", "content": "รันเทสต์ให้หน่อย"},
            {"type": "PLANNER_RESPONSE", "content": "กำลังรัน", "tool_calls": [{"name": "run_command", "args": {"c": "pytest"}}]},
            {"type": "RUN_COMMAND", "content": "9 passed"},
            {"type": "PLANNER_RESPONSE", "content": "เทสต์ผ่านทั้งหมดแล้ว " * 20},
            {"type": "USER_INPUT", "content": "สรุปอีกที"},
            {"type": "PLANNER_RESPONSE", "content": thai},
        ],
    )
    stats = mod.new_manifest_stats()

    out = mod.normalize_antigravity_file(fp, rules, stats)

    assert [r["messages"] for r in out] == [
        [
            {"role": "user", "content": "อธิบาย LoRA หน่อย"},
            {"role": "assistant", "content": thai, "reasoning_content": ""},
        ],
        [
            {"role": "user", "content": "Explain it in English"},
            {"role": "assistant", "content": english, "reasoning_content": ""},
        ],
        [
            {"role": "user", "content": "สรุปอีกที"},
            {"role": "assistant", "content": thai, "reasoning_content": ""},
        ],
    ]
    meta = out[0]["metadata"]
    assert meta["training_use"] == "language_only"
    assert meta["model"] == "gemini-3.8-flash-high"
    assert meta["thinking_tier"] is None
    assert stats["language_only_records"]["antigravity"] == 3
    assert [r["metadata"]["tools_used_earlier"] for r in out] == [False, False, True]
    assert mod.is_model_allowed("antigravity", meta["model"], rules) is False
    # Weaker than every approved Gemini 4 tier
    assert 0 < meta["model_weight"] < mod.get_model_weight("antigravity", "gemini-4-hydrogen-high", rules)


def test_antigravity_model_selection_line_recovers_gemini4_but_unlabelled_stays_excluded(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()
    answer = {"type": "PLANNER_RESPONSE", "thinking": "plan", "content": "สวัสดีครับ"}

    labelled = mod.normalize_antigravity_file(
        _write_antigravity(tmp_path, [_select_model("Gemini 4 Neon (Medium)", "สวัสดี"), answer]),
        rules,
        mod.new_manifest_stats(),
    )
    assert labelled[0]["metadata"]["model"] == "gemini-4-neon-medium"
    assert labelled[0]["metadata"]["training_use"] == "full"
    assert labelled[0]["messages"][-1]["reasoning_content"] == "plan"

    unlabelled = mod.normalize_antigravity_file(
        _write_antigravity(tmp_path, [{"type": "USER_INPUT", "content": "สวัสดี"}, answer]),
        rules,
        mod.new_manifest_stats(),
    )
    assert unlabelled == []


def test_a_turn_with_stray_cjk_on_a_non_chinese_prompt_is_context_only(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()

    assert mod.has_cjk_leakage("ผลลัพธ์คือ 成功 แล้วครับ", "ช่วยเช็กให้หน่อย", rules) is True
    assert mod.has_cjk_leakage("结果是成功的", "请帮我检查一下", rules) is False
    assert mod.has_cjk_leakage("Everything passed cleanly.", "Run pytest", rules) is False

    ag_fp = tmp_path / "transcript_full.jsonl"
    ag_records = [
        {"type": "USER_INPUT", "content": "Run tests and report"},
        {
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-medium",
            "thinking": "Let me check 测试 output.",
            "response": "Tests passed.",
            "tool_calls": [],
        },
        {
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-medium",
            "thinking": "Verify clean summary.",
            "response": "All 8 tests passed.",
            "tool_calls": [],
        },
    ]
    ag_fp.write_text("\n".join(json.dumps(r) for r in ag_records), encoding="utf-8")
    stats = mod.new_manifest_stats()
    out = mod.normalize_antigravity_file(ag_fp, rules, stats)
    assert len(out) == 1
    asst_msgs = [m for m in out[0]["messages"] if m["role"] == "assistant"]
    assert [m["content"] for m in asst_msgs] == ["Tests passed.", "All 8 tests passed."]
    assert [m.get("context_only", False) for m in asst_msgs] == [True, False]  # shown to the later turns, never taught (#74)
    assert stats["untaught_cjk_leakage"] == 1 and stats["dropped_cjk_leakage"] == 0


def test_loop_filter_keeps_long_plan_and_truncates_20k_tool_result():
    mod = load_norm_module()
    rules = load_rules()

    long_plan = "\n".join(
        f"Step {i}: design module_{i} to handle stage_{i} schema validation, "
        f"edge case handling for input_{i}, and integration contract with service_{i + 1}."
        for i in range(1, 35)
    )
    assert len(long_plan) > 2500
    assert mod.classify_thinking_tier(long_plan) == "deep"
    assert mod.analyze_thinking_quality(long_plan, rules)["is_redundant_loop"] is False

    # Oversized tool_result (> 20,000 chars) preserves head, middle error line, and tail
    head = "HEAD_MARKER\n" + ("a" * 10000) + "\n"
    mid = ("b" * 5000) + "\nERROR: critical failure at line 42\n" + ("c" * 5000) + "\n"
    tail = ("d" * 10000) + "\nTAIL_MARKER"
    big = head + mid + tail
    assert len(big) > 30000
    truncated, was_trunc = mod.truncate_tool_result(big, rules)
    assert was_trunc is True
    assert len(truncated) <= 20000
    assert "HEAD_MARKER" in truncated
    assert "TAIL_MARKER" in truncated
    assert "ERROR: critical failure at line 42" in truncated


def test_codex_zst_and_opencode_sqlite_normalize_unified_schema(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()
    rules["global_model_denylist"] = [p for p in rules["global_model_denylist"] if p != "gpt-*"]
    rules["sources"]["codex"]["enabled"] = True
    rules["sources"]["codex"]["model_allowlist"] = ["gpt-6*"]
    rules["sources"]["opencode"]["enabled"] = True
    rules["sources"]["opencode"]["model_allowlist"] = ["gpt-5.6-luna", "gpt-5.6-sol"]

    # Codex .jsonl.zst
    cx_fp = tmp_path / "rollout.jsonl.zst"
    cx_records = [
        {"type": "turn_context", "payload": {"model": "gpt-6.1-sol"}},
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Run pytest"}]}},
        {"type": "response_item", "payload": {"type": "reasoning", "summary": [{"text": "Execute pytest to verify suite."}]}},
        {"type": "response_item", "payload": {"type": "custom_tool_call", "call_id": "c1", "name": "exec", "input": "pytest"}},
        {"type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c1", "output": "8 passed"}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "All 8 tests pass."}]}},
    ]
    cx_fp.write_bytes(zstd.ZstdCompressor().compress(("\n".join(json.dumps(r) for r in cx_records) + "\n").encode("utf-8")))
    cx_stats = mod.new_manifest_stats()
    cx_out = mod.normalize_codex_file(cx_fp, rules, cx_stats)
    assert len(cx_out) == 1
    assert cx_out[0]["metadata"]["source"] == "codex"
    assert cx_out[0]["metadata"]["model"] == "gpt-6.1-sol"
    assert any(m["role"] == "tool" and m["tool_call_id"] == "c1" for m in cx_out[0]["messages"])

    # OpenCode SQLite (read-only) — excludes deepseek/glm & drops Thai prose from GPT-5.6
    db = tmp_path / "opencode.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE message (id TEXT, session_id TEXT, data TEXT)")
    con.execute("CREATE TABLE part (id TEXT, message_id TEXT, session_id TEXT, data TEXT)")
    con.execute("INSERT INTO message VALUES (?, ?, ?)", ("u1", "s1", json.dumps({"role": "user"})))
    con.execute("INSERT INTO message VALUES (?, ?, ?)", ("m_bad", "s1", json.dumps({"role": "assistant", "modelID": "deepseek-v4.1-flash"})))
    con.execute("INSERT INTO message VALUES (?, ?, ?)", ("m_ok", "s1", json.dumps({"role": "assistant", "modelID": "gpt-5.6-sol"})))
    con.execute("INSERT INTO part VALUES (?, ?, ?, ?)", ("p0", "u1", "s1", json.dumps({"type": "text", "text": "Check build"})))
    con.execute("INSERT INTO part VALUES (?, ?, ?, ?)", ("p1", "m_bad", "s1", json.dumps({"type": "text", "text": "DeepSeek output"})))
    con.execute("INSERT INTO part VALUES (?, ?, ?, ?)", ("p2", "m_ok", "s1", json.dumps({"type": "reasoning", "text": "Run build command."})))
    con.execute("INSERT INTO part VALUES (?, ?, ?, ?)", ("p3", "m_ok", "s1", json.dumps({"type": "tool", "callID": "oc1", "tool": "bash", "state": {"status": "completed", "input": {"cmd": "pytest"}, "output": "ok"}})))
    con.execute("INSERT INTO part VALUES (?, ?, ?, ?)", ("p4", "m_ok", "s1", json.dumps({"type": "text", "text": "Build succeeded."})))
    con.commit()
    con.close()

    oc_stats = mod.new_manifest_stats()
    oc_out = mod.normalize_opencode_db(db, rules, oc_stats)
    assert len(oc_out) == 1
    assert oc_out[0]["metadata"]["source"] == "opencode"
    assert oc_out[0]["metadata"]["model"] == "gpt-5.6-sol"
    assert all("DeepSeek" not in (m.get("content") or "") for m in oc_out[0]["messages"])


def test_antigravity_session_starting_with_system_message_is_recovered(tmp_path: Path):
    mod = load_norm_module()
    rules = load_rules()
    fp = _write_antigravity(
        tmp_path,
        [
            {"type": "SYSTEM_MESSAGE", "content": "Investigate the auth bug and run pytest."},
            {
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-medium",
                "thinking": "Check auth tests first.",
                "response": "",
                "tool_calls": [{"id": "c1", "name": "run_command", "args": {"CommandLine": "pytest"}}],
            },
            {"type": "RUN_COMMAND", "content": "10 passed"},
            {"type": "SYSTEM_MESSAGE", "content": "Background notification noise."},
            {
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-medium",
                "thinking": "All green.",
                "response": "All 10 tests pass.",
                "tool_calls": [],
            },
        ],
    )
    stats = mod.new_manifest_stats()
    out = mod.normalize_antigravity_file(fp, rules, stats)
    assert len(out) == 1
    assert out[0]["metadata"]["source"] == "antigravity"
    assert out[0]["metadata"]["model"] == "gemini-4-neon-medium"
    assert out[0]["messages"][0] == {"role": "user", "content": "Investigate the auth bug and run pytest."}
    assert all("Background notification noise" not in (m.get("content") or "") for m in out[0]["messages"])


def test_one_or_two_self_check_words_are_not_a_loop():
    """A density alone made one "wait" in a 300-character thought a loop, and the whole turn was lost (#72)."""
    mod = load_norm_module()
    rules = load_rules()
    thought = ("The build ran slower than usual, which I put down to machine load. The verify step started right after it, "
               "so it may have read a folder that was still being written. {} I will run the build on its own, check the "
               "time stamp of the bundle, and only then start the browser test against the fresh output folder.")
    for words in ("I should wait for it.", "Actually, I should wait for it."):
        text = thought.format(words)
        assert 300 <= len(text) < 420
        assert mod.analyze_thinking_quality(text, rules)["is_redundant_loop"] is False
    assert mod.analyze_thinking_quality(thought.format("Wait. Actually, wait."), rules)["is_redundant_loop"] is True


def _claude_session(path: Path, *turns: tuple[str, str, str]) -> Path:
    """A Claude Code log with one Bash call per (model, thinking, command)."""
    lines = [{"type": "user", "message": {"content": "Build the hotel page and check it."}}]
    for i, (model, thinking, command) in enumerate(turns):
        lines.append({"type": "assistant", "message": {"id": f"msg_{i}", "model": model, "content": [
            {"type": "thinking", "thinking": thinking}, {"type": "tool_use", "id": f"tc_{i}", "name": "Bash", "input": {"command": command}}]}})
        lines.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"tc_{i}", "content": f"out {i}"}]}})
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in lines), encoding="utf-8")
    return path


def test_a_turn_of_another_model_than_the_first_says_so(tmp_path: Path):
    """A session that starts on Opus 5.5 and goes on with Fable 5.2 was judged as Opus 5.5 to its end (#74)."""
    mod = load_norm_module()
    fp = _claude_session(tmp_path / "s.jsonl", ("claude-opus-5-5", "Look first.", "ls"), ("claude-fable-5-2", "Now build.", "make"))
    [rec] = mod.normalize_claude_file(fp, load_rules(), mod.new_manifest_stats())
    assert rec["metadata"]["model"] == "claude-opus-5-5"
    assert [m.get("model") for m in rec["messages"] if m["role"] == "assistant"] == [None, "claude-fable-5-2"]


def test_claude_normalization_carries_the_source_session_uuid(tmp_path: Path):
    """v5.2 registry joins raw transcripts by UUID; keep it on the normalized record without changing existing keys."""
    mod = load_norm_module()
    fp = _claude_session(tmp_path / "11111111-2222-3333-4444-555555555555.jsonl",
                         ("claude-opus-5-5", "Look first.", "ls"))
    [rec] = mod.normalize_claude_file(fp, load_rules(), mod.new_manifest_stats())
    assert rec["metadata"]["source_session_uuid"] == "11111111-2222-3333-4444-555555555555"
    assert {"source", "model", "model_weight", "has_recovery", "parallel_tool_calls",
            "has_thai_prose", "thinking_tier", "training_use"} <= set(rec["metadata"])


def test_claude_subagent_normalization_joins_to_the_parent_session_uuid(tmp_path: Path):
    """Subagent files are named agent-*.jsonl; their provenance must point at the parent session UUID."""
    mod = load_norm_module()
    parent = tmp_path / "11111111-2222-3333-4444-555555555555"
    subagents = parent / "subagents"
    subagents.mkdir(parents=True)
    fp = _claude_session(subagents / "agent-a9ae0fe677034b55f.jsonl",
                         ("claude-opus-5-5", "Look first.", "ls"))
    [rec] = mod.normalize_claude_file(fp, load_rules(), mod.new_manifest_stats())
    assert rec["metadata"]["source_session_uuid"] == parent.name

    # A non-UUID filename must not fabricate a provenance key.
    other = _claude_session(tmp_path / "notes.jsonl", ("claude-opus-5-5", "Look first.", "ls"))
    [other_rec] = mod.normalize_claude_file(other, load_rules(), mod.new_manifest_stats())
    assert "source_session_uuid" not in other_rec["metadata"]


def test_a_turn_that_quotes_cjk_keeps_its_call_and_its_result(tmp_path: Path):
    mod = load_norm_module()
    fp = _claude_session(tmp_path / "s.jsonl", ("claude-fable-5-2", "The sign reads ホテル.", "make sign"), ("claude-fable-5-2", "Check it.", "make check"))
    [rec] = mod.normalize_claude_file(fp, load_rules(), mod.new_manifest_stats())
    assert [m["role"] for m in rec["messages"]] == ["user", "assistant", "tool", "assistant", "tool"]
    assert [m.get("context_only", False) for m in rec["messages"] if m["role"] == "assistant"] == [True, False]


def test_cjk_leakage_filter_also_sees_hangul_and_kana(tmp_path: Path):
    """#21: a Gemini report leaked `เก็บ정보`; Korean and Japanese are CJK leakage too."""
    mod = load_norm_module()
    rules = load_rules()

    assert mod.has_cjk_leakage("เก็บ정보 ที่สั่งไว้ครบแล้ว", "เก็บข้อมูลให้หน่อย", rules) is True
    assert mod.has_cjk_leakage("The file is ファイル now", "Read the file", rules) is True
    assert mod.has_cjk_leakage("정보를 저장했습니다", "정보를 저장해 주세요", rules) is False
    assert mod.has_cjk_leakage("保存しました", "保存してください", rules) is False


def test_claude_fable_sessions_are_teacher_logs_at_the_top_weight():
    """Fable 5.2 == Opus 5.6 (co-Tier 1, 2.0) > Opus 5.5 / Sonnet 5.6 (1.0), and Fable 5.2 / Opus 5.6 Thai prose is allowed."""
    mod = load_norm_module()
    rules = load_rules()
    assert mod.is_model_allowed("claude", "claude-fable-5-2", rules) is True
    assert mod.get_model_weight("claude", "claude-fable-5-2", rules) == mod.get_model_weight("claude", "claude-opus-5-6", rules) == 3.0
    assert mod.get_model_weight("claude", "claude-opus-5-6", rules) > mod.get_model_weight("claude", "claude-opus-5-5", rules)
    assert mod.get_model_weight("claude", "claude-opus-5-5", rules) == mod.get_model_weight("claude", "claude-sonnet-5-6", rules)
    # Model-level Thai prose policy: Fable 5.2 & Opus 5.6 allowed, Opus 5.5 & Sonnet 5.6 dropped
    assert mod.should_drop_thai_prose("claude", "สรุปงานเรียบร้อยแล้วครับ", rules, model="claude-fable-5-2") is False
    assert mod.should_drop_thai_prose("claude", "สรุปงานเรียบร้อยแล้วครับ", rules, model="claude-opus-5-6") is False
    assert mod.should_drop_thai_prose("claude", "สรุปงานเรียบร้อยแล้วครับ", rules, model="claude-opus-5-5") is True
    assert mod.should_drop_thai_prose("claude", "สรุปงานเรียบร้อยแล้วครับ", rules, model="claude-sonnet-5-6") is True
    assert mod.is_model_allowed("claude", "claude-haiku-5-5", rules) is False


def test_a_name_or_a_token_right_after_a_literal_backslash_b_is_redacted():
    """#88: in the source of a regular expression the character before it is the `b` of the escape, a word character."""
    mod = load_norm_module()
    local_user = Path.home().name
    if len(local_user) >= 3:
        clean, hits = mod.redact_text("re.compile(r'\\b" + local_user + "\\b')")
        assert (clean, hits) == ("re.compile(r'\\b<USER>\\b')", 1)
        inside = "ab" + local_user + "cd"
        assert mod.redact_text(inside) == (inside, 0)
    clean, hits = mod.redact_text("re.search(r'\\b" + FAKE_CREDENTIALS["github_server"] + "', text)")
    assert (clean, hits) == ("re.search(r'\\b[REDACTED]', text)", 1)


def test_redacts_msys_git_bash_paths_and_virtual_lan_ips():
    """#98: Git-Bash /c/Users/... and /d/Github/... paths and 26.x.x.x virtual-LAN IPs must be masked."""
    mod = load_norm_module()
    raw = (
        'cd /d/Github/acme-shop/apps/dashboard; export PATH="$PATH:/c/Users/alice/.local/bin"\n'
        "curl http://26.142.88.19:8080/api && ping 26.5.10.2"
    )
    cleaned, hits = mod.redact_text(raw)
    assert hits >= 4
    assert "/d/Github" not in cleaned
    assert "/c/Users" not in cleaned
    assert "alice" not in cleaned
    assert "26.142.88.19" not in cleaned
    assert "26.5.10.2" not in cleaned
    assert "<REPO>/acme-shop/apps/dashboard" in cleaned
    assert "<WORKSPACE>/.local/bin" in cleaned
    assert "http://10.0.0.1:8080/api" in cleaned
    # Version numbers starting with v26.1.2.3 or localhost must stay untouched
    keep = "node v26.1.2.3 listening on 127.0.0.1:3000"
    assert mod.redact_text(keep) == (keep, 0)


@pytest.mark.parametrize("raw, want", [
    ('PYTHONPATH="D:/Github/acme-shop;D:/Github/acme-shop/tests/cpu" uv run pytest', 'PYTHONPATH="<REPO>/acme-shop;<REPO>/acme-shop/tests/cpu" uv run pytest'),
    ("sed 's#D:/Github/acme-shop/a#D:/Github/acme-wt/a#' run.sh", "sed 's#<REPO>/acme-shop/a#<REPO>/acme-wt/a#' run.sh"),
    ("PATH=/c/Users/alice/bin:/c/Users/alice/.local/bin:/usr/bin", "PATH=<WORKSPACE>/bin:<WORKSPACE>/.local/bin:/usr/bin"),
    (r"$env:PATH = 'C:\Users\alice\bin;C:\Users\alice\go\bin'", "$env:PATH = '<WORKSPACE>/bin;<WORKSPACE>/go/bin'"),
    ("Select-String -Path D:/Github/acme-shop/a.py,d:/Github/acme-shop/b.py -Pattern x", "Select-String -Path <REPO>/acme-shop/a.py,<REPO>/acme-shop/b.py -Pattern x"),
    ("ls /home/alice/home/index.html /Users/alice/Users/list.txt", "ls <WORKSPACE>/home/index.html <WORKSPACE>/Users/list.txt"),  # one path, not two
    ("echo ok >/home/alice/out.txt", "echo ok ><WORKSPACE>/out.txt"),
    (r"sed s/old/D:\/Github\/acme-shop\/wt/ a.py; ls C:\/Users\/alice\/wt", "sed s/old/<REPO>/acme-shop/wt/ a.py; ls <WORKSPACE>/wt"),  # separators escaped for sed
    ("cd C://Github/acme-shop && ls", "cd <REPO>/acme-shop && ls"),  # a doubled slash is still a drive path, not a scheme
])


def test_every_path_of_a_list_of_paths_is_masked(raw, want):
    """A path joined to the one before it by `;`, `:`, `#` or `,` was written out again as the tail of the first (#98)."""
    assert load_norm_module().redact_text(raw)[0] == want


@pytest.mark.parametrize("scheme", ["http", "https", "ssh", "git", "ftp", "file", "HTTPS", "SSH"])
def test_url_schemes_are_not_masked_as_local_repo_paths(scheme):
    """A URL scheme must not be read as a drive letter (#141, #148)."""
    mod = load_norm_module()
    url = f"{scheme}://github.com/Slow-Inc/MinosFT"
    cleaned, hits = mod.redact_text(f"see {url} and D:/Github/Slow-Inc/MinosFT")
    assert url in cleaned
    assert "D:/Github" not in cleaned
    assert "<REPO>/Slow-Inc/MinosFT" in cleaned
    assert hits >= 1


@pytest.mark.parametrize("raw, expected, expected_hits", [
    (r"D:\Github\first\r\nD:\Github\second", r"<REPO>/first\r\n<REPO>/second", 2),
    (r"D:\Github\first\rD:\Github\second", r"<REPO>/first\r<REPO>/second", 2),
    (r"D:\Github\first\nD:\Github\second", r"<REPO>/first\n<REPO>/second", 2),
    (r"D:\Github\first\tD:\Github\second", r"<REPO>/first\t<REPO>/second", 2),
    (r"C:\Users\a\first.py\tC:\Users\a\second.py", r"<WORKSPACE>/first.py\t<WORKSPACE>/second.py", 2),
    (r"x\tD:\Github\second", r"x\t<REPO>/second", 1),
    (r"x\nD:\Github\second", r"x\n<REPO>/second", 1),
])
def test_escaped_newline_or_tab_before_adjacent_repo_paths_is_still_masked(raw, expected, expected_hits):
    """The URL-scheme guard must not regress repo paths after escaped newline/tab sequences (#148)."""
    mod = load_norm_module()
    cleaned, hits = mod.redact_text(raw)
    assert cleaned == expected
    assert hits == expected_hits


def test_folders_starting_with_escape_letters_are_still_one_path():
    """A path segment like `\\test` must not be cut at its leading `\\t` (#148)."""
    mod = load_norm_module()
    cleaned, hits = mod.redact_text(r"C:\Github\test\etc\new\file.py")
    assert cleaned == "<REPO>/test/etc/new/file.py"
    assert hits == 1


def test_vietnamese_diacritics_in_thai_prose_counts_as_cross_language_leakage():
    """#98: Qwen4 leaked `khối` inside Thai prose (`198,000 เป็น khốisolid`); catch it unless asked for."""
    mod = load_norm_module()
    rules = load_rules()
    assert mod.has_cjk_leakage("สรุป (~222,000 ว็อกเซล, 198,000 เป็น khốisolid):", "สร้างเจดีย์ voxel", rules) is True
    assert mod.has_cjk_leakage("คำว่า khối แปลว่าบล็อก", "แปลคำว่า khối เป็นภาษาไทย", rules) is False
    assert mod.has_cjk_leakage("Clean café layout with résumé section.", "Build a cafe page", rules) is False


def test_excluded_project_patterns_skip_minosft_and_home_root_logs(tmp_path: Path):
    """#98: Meta sessions inside MinosFT itself and home-root C--Users-* folders are excluded."""
    mod = load_norm_module()
    rules = load_rules()
    for folder in ("D--Github-MinosFT", "D--Github-MinosFT-19", "C--Users-alice"):
        d = tmp_path / folder
        d.mkdir()
        fp = _claude_session(d / "s.jsonl", ("claude-opus-5-6", "Check rules.", "pytest"))
        assert mod.is_excluded_project_file(fp, rules) is True
    ok_dir = tmp_path / "D--Github-Opus-5-6-Frontend-Benchmark-o12"
    ok_dir.mkdir()
    ok_fp = _claude_session(ok_dir / "s.jsonl", ("claude-opus-5-6", "Build UI.", "npm test"))
    assert mod.is_excluded_project_file(ok_fp, rules) is False


def test_extracts_and_downscales_deduplicated_images_from_claude_logs(tmp_path: Path):
    """#98: Base64 PNG/JPEG tool_result images are saved once, downscaled to <=1024px, and linked on the message."""
    import base64
    import io
    from PIL import Image

    mod = load_norm_module()
    rules = load_rules()
    img = Image.new("RGB", (1600, 900), color=(40, 120, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    lines = [
        {"type": "user", "message": {"content": "Build the 3D scene and inspect a screenshot."}},
        {
            "type": "assistant",
            "message": {
                "id": "m1",
                "model": "claude-opus-5-6",
                "content": [
                    {"type": "thinking", "thinking": "Read the captured screenshot."},
                    {"type": "tool_use", "id": "tc_img", "name": "Read", "input": {"file_path": "shot.png"}},
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tc_img",
                        "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}}],
                    }
                ]
            },
        },
        {
            "type": "assistant",
            "message": {
                "id": "m2",
                "model": "claude-opus-5-6",
                "content": [
                    {"type": "thinking", "thinking": "The framing looks balanced."},
                    {"type": "text", "text": "Verified the screenshot."},
                ],
            },
        },
    ]
    fp = tmp_path / "D--Github-Frontend" / "img_session.jsonl"
    fp.parent.mkdir()
    fp.write_text("\n".join(json.dumps(r) for r in lines), encoding="utf-8")

    imgs_dir = tmp_path / "images"
    stats = mod.new_manifest_stats()
    [rec] = mod.normalize_claude_file(fp, rules, stats, images_dir=imgs_dir, max_image_edge=1024)
    tool_msg = next(m for m in rec["messages"] if m["role"] == "tool")
    assert len(tool_msg["images"]) == 1
    meta = tool_msg["images"][0]
    assert meta["width"] == 1024 and meta["height"] == 576
    saved = imgs_dir / meta["path"]
    assert saved.is_file()
    with Image.open(saved) as reloaded:
        assert reloaded.size == (1024, 576)

    # Re-running on the same image deduplicates cleanly
    [rec2] = mod.normalize_claude_file(fp, rules, stats, images_dir=imgs_dir, max_image_edge=1024)
    assert rec2["messages"][2]["images"][0]["path"] == meta["path"]
    assert len(list(imgs_dir.iterdir())) == 1

    # A later run with another size limit finds the file of the first: the size it reports is that of the file
    [rec3] = mod.normalize_claude_file(fp, rules, stats, images_dir=imgs_dir, max_image_edge=512)
    assert rec3["messages"][2]["images"][0] == meta


def test_only_a_picture_that_a_file_tool_returned_is_extracted(tmp_path: Path):
    """#98: redaction reads text. A screenshot that the user pasted showed real names, e-mail addresses and a home folder,
    and the real browser was on signed-in dashboards; a picture file that the session read is what the agent rendered."""
    import base64
    import io
    from PIL import Image

    mod = load_norm_module()
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color=(40, 120, 200)).save(buf, format="PNG")
    picture = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode("ascii")}}

    def turn(n, tool, args):
        return [{"type": "assistant", "message": {"id": f"m{n}", "model": "claude-opus-5-6", "content": [
                    {"type": "thinking", "thinking": "Look at it."}, {"type": "tool_use", "id": f"tc{n}", "name": tool, "input": args}]}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"tc{n}", "content": [picture]}]}}]

    lines = [{"type": "user", "message": {"content": [{"type": "text", "text": "Why do I see this on every pull request?"}, picture]}},
             *turn(1, "mcp__claude-in-chrome__computer", {"action": "screenshot", "tabId": 7}), *turn(2, "Read", {"file_path": "shot.png"}),
             {"type": "assistant", "message": {"id": "m3", "model": "claude-opus-5-6", "content": [{"type": "text", "text": "It is the default reviewer rule."}]}}]
    fp = tmp_path / "D--Github-Frontend" / "s.jsonl"
    fp.parent.mkdir()
    fp.write_text("\n".join(json.dumps(r) for r in lines), encoding="utf-8")
    stats = mod.new_manifest_stats()
    [rec] = mod.normalize_claude_file(fp, load_rules(), stats, images_dir=tmp_path / "images")
    assert [(m["role"], len(m.get("images") or ())) for m in rec["messages"] if m["role"] != "assistant"] == [("user", 0), ("tool", 0), ("tool", 1)]
    assert stats["extracted_images"] == 1 and stats["dropped_base64_blocks"] == 2
    assert len(list((tmp_path / "images").iterdir())) == 1
