"""Pluggable multimodal LLM providers for the v5 autonomous pipeline.

Zero external dependencies (Python stdlib `urllib` + `subprocess` only):
- `OpenAICompatClient`: local `strata.exe` (Qwen4-35B-A3B VL), DeepSeek API
  (`deepseek-v4.1-flash` 1241 multimodal), or any OpenAI-compatible server.
- `AnthropicAPIClient`: direct `/v1/messages` multimodal API.
- `ClaudeCLIBlindClient`: headless `claude --print` with strict Layer-1
  environment isolation (empty neutral temp `cwd`, `--safe-mode`, `--tools ""`,
  `--disable-slash-commands`, `--no-session-persistence`, `--system-prompt`,
  and native multimodal `stream-json` input/output).
- `MockClient`: deterministic offline provider for unit tests & dry-runs.
"""
from __future__ import annotations

import atexit
import base64
import json
import mimetypes
import os
import random
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol


@dataclass
class ProviderResponse:
    text: str
    reasoning: str = ""
    stop_reason: str = ""
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    provider_name: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse: ...


def encode_image_b64(path: Path) -> tuple[str, str]:
    """Read an image file and return (media_type, base64_str)."""
    mime, _ = mimetypes.guess_type(str(path))
    if not mime or not mime.startswith("image/"):
        ext = path.suffix.lower()
        mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(
            ext, "image/jpeg"
        )
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return mime, data


class OpenAICompatClient:
    """Multimodal OpenAI-compatible client (strata.exe Qwen4 VL, DeepSeek v4.1-flash, etc.)."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "EMPTY",
        timeout: int = 300,
        max_retries: int = 4,
        extra_body: dict[str, Any] | None = None,
        name: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key or "EMPTY"
        self.timeout = timeout
        self.max_retries = max_retries
        self.extra_body = dict(extra_body or {})
        self.name = name or f"openai-compat:{model}"

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse:
        img_paths = [p for p in (images or []) if p.exists()]
        if img_paths:
            user_content: Any = [{"type": "text", "text": user_prompt}]
            for p in img_paths:
                mime, b64 = encode_image_b64(p)
                user_content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
        else:
            user_content = user_prompt

        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            **self.extra_body,
        }
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        if json_schema is not None:
            body["response_format"] = {"type": "json_object"}

        endpoint = self.base_url if self.base_url.endswith("/chat/completions") else f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json", "User-Agent": "MinosFT-Pipeline/1.0"}
        if self.api_key and self.api_key != "EMPTY":
            headers["Authorization"] = f"Bearer {self.api_key}"

        t0 = time.monotonic()
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(endpoint, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                choice = data["choices"][0]
                msg = choice["message"]
                usage = data.get("usage") or {}
                return ProviderResponse(
                    text=(msg.get("content") or "").strip(),
                    reasoning=(msg.get("reasoning_content") or "").strip(),
                    stop_reason=str(choice.get("finish_reason") or ""),
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    input_tokens=int(usage.get("prompt_tokens") or 0),
                    output_tokens=int(usage.get("completion_tokens") or 0),
                    provider_name=self.name,
                    raw=data,
                )
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8", errors="replace")[:400]
                except Exception:
                    pass
                last_err = RuntimeError(f"HTTP {e.code} from {endpoint}: {err_body}")
                if e.code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(min(30.0, 2.0 * (2**attempt)))
                    continue
                raise last_err from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = e
                if attempt + 1 < self.max_retries:
                    time.sleep(min(30.0, 2.0 * (2**attempt)))
                    continue
                raise
        raise RuntimeError(f"OpenAICompatClient exhausted retries: {last_err}")


class AnthropicAPIClient:
    """Direct Anthropic /v1/messages multimodal client (optional Stage 1 / Calibration backend)."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str = "https://api.anthropic.com",
        timeout: int = 300,
        max_retries: int = 4,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.name = f"anthropic-api:{model}"

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.4,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse:
        content: list[dict[str, Any]] = []
        for p in images or []:
            if p.exists():
                mime, b64 = encode_image_b64(p)
                content.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": mime, "data": b64},
                    }
                )
        content.append({"type": "text", "text": user_prompt})

        body: dict[str, Any] = {
            "model": self.model,
            "system": system_prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": content}],
        }
        endpoint = f"{self.base_url}/v1/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        t0 = time.monotonic()
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(endpoint, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                texts = [b.get("text", "") for b in (data.get("content") or []) if isinstance(b, dict) and b.get("type") == "text"]
                usage = data.get("usage") or {}
                return ProviderResponse(
                    text="\n".join(texts).strip(),
                    stop_reason=str(data.get("stop_reason") or ""),
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    input_tokens=int(usage.get("input_tokens") or 0),
                    output_tokens=int(usage.get("output_tokens") or 0),
                    provider_name=self.name,
                    raw=data,
                )
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8", errors="replace")[:400]
                except Exception:
                    pass
                last_err = RuntimeError(f"HTTP {e.code} from {endpoint}: {err_body}")
                if e.code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(min(30.0, 2.0 * (2**attempt)))
                    continue
                raise last_err from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = e
                if attempt + 1 < self.max_retries:
                    time.sleep(min(30.0, 2.0 * (2**attempt)))
                    continue
                raise
        raise RuntimeError(f"AnthropicAPIClient exhausted retries: {last_err}")


class ClaudeCLIBlindClient:
    """Headless sandboxed wrapper around `claude --print` with strict Layer-1 environment lock.

    Strict In-Environment Sandbox Guarantees (Teacher can NEVER leave its environment
    or access anything outside the exact causal turn context provided):
    - Spawns inside a freshly created empty temp directory (never the training repo; zero `--add-dir`).
    - Uses `--restricted` + `--safe-mode` (removes shell/code/web tools, ignores user/project/local
      settings, CLAUDE.md, skills, plugins, hooks, custom commands, auto-memory).
    - Uses `--tools ""`, `--strict-mcp-config`, `--mcp-config '{"mcpServers":{}}'`, `--no-chrome`,
      `--disable-slash-commands`, `--permission-prompts none` (zero built-in tools, zero MCP,
      zero browser/network, zero disk reads).
    - Uses `--no-session-persistence` and `--system-prompt-snapshot off` (writes zero session state).
    - Replaces the entire system prompt via `--system-prompt` (no default harness identity).
    - Uses `--input-format stream-json --output-format stream-json` so real base64 images
      from that exact turn's causal history are attached natively.
    """

    def __init__(
        self,
        *,
        model: str = "claude-opus-5-6",
        effort: str = "medium",
        claude_bin: str = "pure-claude",
        timeout: int = 300,
    ) -> None:
        self.model = model
        self.effort = effort
        self.claude_bin = claude_bin
        self.timeout = timeout
        self.name = f"{claude_bin}-blind:{model}:{effort}"

    def _resolve_binary_and_settings(self) -> tuple[str, Path | None]:
        """Resolve executable directly (avoiding Windows .cmd quoting issues) while honoring pure-claude settings."""
        is_pure = "pure-claude" in Path(self.claude_bin).stem.lower()
        pure_settings = Path.home() / ".claude" / "pure-claude-settings.json"
        settings_path = pure_settings if (is_pure and pure_settings.exists()) else None

        if is_pure:
            direct = shutil.which("claude")
            if direct:
                return direct, settings_path
        resolved = shutil.which(self.claude_bin) or self.claude_bin
        return resolved, settings_path

    def build_command(
        self,
        *,
        system_prompt: str = "",
        system_prompt_file: Path | None = None,
        empty_mcp_file: Path | None = None,
        json_schema: dict[str, Any] | None = None,
        has_images: bool = False,
    ) -> list[str]:
        exe, pure_settings = self._resolve_binary_and_settings()
        cmd = [
            exe,
            "--print",
            "--safe-mode",
            "--restricted",
            "--tools",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            str(empty_mcp_file) if empty_mcp_file is not None else '{"mcpServers":{}}',
            "--no-chrome",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--permission-prompts",
            "none",
            "--system-prompt-snapshot",
            "off",
            "--model",
            self.model,
            "--effort",
            self.effort,
        ]
        if pure_settings is not None:
            cmd.extend(["--settings", str(pure_settings)])
        if system_prompt_file is not None:
            cmd.extend(["--system-prompt-file", str(system_prompt_file)])
        else:
            cmd.extend(["--system-prompt", system_prompt])
        if json_schema is not None:
            cmd.extend(["--json-schema", json.dumps(json_schema, separators=(",", ":"))])
        if has_images:
            cmd.extend(["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"])
        else:
            cmd.extend(["--output-format", "json"])
        return cmd

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.4,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse:
        img_paths = [p for p in (images or []) if p.exists()]
        has_images = bool(img_paths)

        if has_images:
            blocks: list[dict[str, Any]] = []
            for p in img_paths:
                mime, b64 = encode_image_b64(p)
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}})
            blocks.append({"type": "text", "text": user_prompt})
            stdin_payload = json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}, ensure_ascii=False) + "\n"
        else:
            stdin_payload = user_prompt

        # Run inside an isolated empty temp directory so workspace path never leaks.
        # Write system prompt and empty MCP config to temp files to avoid OS CLI quoting limits.
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="agent_work_") as neutral_dir:
            ndir = Path(neutral_dir)
            sys_file = ndir / "system_prompt.txt"
            sys_file.write_text(system_prompt, encoding="utf-8")
            mcp_file = ndir / "empty_mcp.json"
            mcp_file.write_text('{"mcpServers":{}}', encoding="utf-8")
            cmd = self.build_command(
                system_prompt_file=sys_file,
                empty_mcp_file=mcp_file,
                json_schema=json_schema,
                has_images=has_images,
            )
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith("MINOSFT")}
            env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
            proc = subprocess.run(
                cmd,
                input=stdin_payload,
                text=True,
                encoding="utf-8",
                capture_output=True,
                cwd=neutral_dir,
                env=env,
                timeout=self.timeout,
                check=False,
            )
        latency_ms = int((time.monotonic() - t0) * 1000)
        out = proc.stdout.strip()

        def _parse_envelope() -> dict[str, Any] | None:
            if not out:
                return None
            if has_images:
                result_obj: dict[str, Any] = {}
                for line in out.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(ev, dict) and ev.get("type") == "result":
                        result_obj = ev
                return result_obj or None
            try:
                env_obj = json.loads(out)
                return env_obj if isinstance(env_obj, dict) else None
            except json.JSONDecodeError:
                return None

        envelope = _parse_envelope()
        if envelope is not None:
            is_refusal = (
                int(envelope.get("safety_stops") or 0) > 0
                or str(envelope.get("stop_reason") or "").lower() == "refusal"
            )
            if proc.returncode == 0 or is_refusal:
                structured = envelope.get("structured_output")
                text = (
                    json.dumps(structured, ensure_ascii=False)
                    if structured is not None
                    else str(envelope.get("result") or "")
                )
                usage = envelope.get("usage") or {}
                stop_reason = "refusal" if is_refusal else str(
                    envelope.get("stop_reason") or envelope.get("subtype") or ""
                )
                return ProviderResponse(
                    text=text.strip(),
                    stop_reason=stop_reason,
                    latency_ms=latency_ms,
                    input_tokens=int(usage.get("input_tokens") or 0),
                    output_tokens=int(usage.get("output_tokens") or 0),
                    provider_name=self.name,
                    raw=envelope,
                )

        if proc.returncode != 0:
            raise RuntimeError(
                f"ClaudeCLIBlindClient failed (exit={proc.returncode}): {(proc.stderr or proc.stdout)[:500]}"
            )
        raise RuntimeError(f"ClaudeCLIBlindClient returned empty/unparseable output: {out[:300]!r}")


class OpenCodeCLIClient:
    """Headless sandboxed wrapper around `opencode run` (e.g., `opencode-go/deepseek-v4.1-flash`).

    Sandbox & efficiency guarantees:
    - Overrides config via `OPENCODE_CONFIG_CONTENT={"mcp":{},"plugin":[],"permission":"deny"}`
      so external MCP tool schemas (~79k tokens) are stripped and all tool calls are denied.
    - Runs inside an isolated empty temp directory via `--dir`.
    - Uses `--pure`, `--format json`, `--thinking`, and pipes the full prompt via `stdin`
      (avoiding OS CLI length limits).
    - Attaches real images via repeated `-f <image_path>` flags.
    """

    def __init__(
        self,
        *,
        model: str = "opencode-go/deepseek-v4.1-flash",
        variant: str | None = None,
        api_key: str = "",
        opencode_bin: str = "opencode",
        timeout: int = 240,
        max_retries: int = 5,
        on_throttle: Callable[[str], None] | None = None,
    ) -> None:
        self.model = model
        self.variant = variant
        self.api_key = api_key
        self.opencode_bin = opencode_bin
        self.timeout = timeout
        self.max_retries = max_retries
        self.on_throttle = on_throttle
        self.name = f"opencode-cli:{model}"

    def build_command(self, *, work_dir: Path, images: list[Path] | None = None) -> list[str]:
        exe = shutil.which(self.opencode_bin) or self.opencode_bin
        cmd = [
            exe,
            "run",
            "--pure",
            "-m",
            self.model,
            "--format",
            "json",
            "--thinking",
            "--dir",
            str(work_dir),
        ]
        if self.variant:
            cmd.extend(["--variant", self.variant])
        for img in images or []:
            if img.exists():
                cmd.extend(["-f", str(img.resolve())])
        return cmd

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.4,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse:
        combined_prompt = (
            f"=== SYSTEM INSTRUCTIONS ===\n{system_prompt}\n\n"
            f"=== TASK ===\n{user_prompt}\n"
        )
        t0 = time.monotonic()
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            attempt_timeout = min(600, self.timeout + attempt * 60)
            try:
                with tempfile.TemporaryDirectory(prefix="oc_work_") as neutral_dir:
                    ndir = Path(neutral_dir)
                    cmd = self.build_command(work_dir=ndir, images=images)
                    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("MINOSFT")}
                    oc_cfg: dict[str, Any] = {"mcp": {}, "plugin": [], "permission": "deny"}
                    if self.api_key and "/" in self.model:
                        prov_id = self.model.split("/", 1)[0]
                        oc_cfg["provider"] = {prov_id: {"options": {"apiKey": self.api_key}}}
                    env["OPENCODE_CONFIG_CONTENT"] = json.dumps(oc_cfg)
                    proc = subprocess.run(
                        cmd,
                        input=combined_prompt,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        capture_output=True,
                        cwd=neutral_dir,
                        env=env,
                        timeout=attempt_timeout,
                        check=False,
                    )
                latency_ms = int((time.monotonic() - t0) * 1000)
                if proc.returncode != 0 and not proc.stdout.strip():
                    raise RuntimeError(f"OpenCodeCLIClient failed (exit={proc.returncode}): {(proc.stderr or '')[:500]}")

                texts: list[str] = []
                reasonings: list[str] = []
                in_tok = out_tok = rsn_tok = 0
                cost = 0.0
                stop_reason = ""
                last_finish: dict[str, Any] = {}

                for line in (proc.stdout or "").splitlines():
                    line = line.strip()
                    if not line or not line.startswith("{"):
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    etype = ev.get("type")
                    part = ev.get("part") or {}
                    if etype == "text" and isinstance(part.get("text"), str):
                        texts.append(part["text"])
                    elif etype == "reasoning" and isinstance(part.get("text"), str):
                        reasonings.append(part["text"])
                    elif etype == "step_finish":
                        last_finish = part
                        stop_reason = str(part.get("reason") or stop_reason)
                        toks = part.get("tokens") or {}
                        in_tok += int(toks.get("input") or 0)
                        out_tok += int(toks.get("output") or 0)
                        rsn_tok += int(toks.get("reasoning") or 0)
                        cost += float(part.get("cost") or 0.0)
                    elif etype == "error":
                        raise RuntimeError(f"OpenCodeCLIClient error event: {ev}")

                final_text = "\n".join(texts).strip()
                if not final_text and proc.returncode != 0:
                    raise RuntimeError(f"OpenCodeCLIClient failed (exit={proc.returncode}): {(proc.stderr or proc.stdout)[:500]}")

                return ProviderResponse(
                    text=final_text,
                    reasoning="\n".join(reasonings).strip(),
                    stop_reason=stop_reason,
                    latency_ms=latency_ms,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    reasoning_tokens=rsn_tok,
                    cost_usd=round(cost, 6),
                    provider_name=self.name,
                    raw=last_finish,
                )
            except subprocess.TimeoutExpired as exc:
                last_err = TimeoutError(f"OpenCodeCLIClient timed out after {attempt_timeout}s (attempt {attempt + 1}/{self.max_retries})")
                if self.on_throttle is not None:
                    self.on_throttle(f"timeout_{attempt_timeout}s")
                if attempt + 1 < self.max_retries:
                    delay = random.uniform(0.6, 1.4) * min(60.0, 4.0 * (2**attempt))
                    time.sleep(delay)
                    continue
                raise last_err from exc
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                is_overload = any(
                    k in msg
                    for k in (
                        "429",
                        "rate",
                        "too many",
                        "timeout",
                        "timed out",
                        "overloaded",
                        "busy",
                        "500",
                        "502",
                        "503",
                        "504",
                        "isretryable",
                        "connection",
                        "econnreset",
                        "etimedout",
                        "socket",
                    )
                )
                if is_overload and self.on_throttle is not None:
                    self.on_throttle("api_overload_or_timeout")
                if is_overload and attempt + 1 < self.max_retries:
                    delay = random.uniform(0.6, 1.4) * min(60.0, 4.0 * (2**attempt))
                    time.sleep(delay)
                    continue
                raise
        raise RuntimeError(f"OpenCodeCLIClient exhausted retries: {last_err}")


class OpenCodeServeClient:
    """Ultra-low-RAM high-concurrency client backed by a pool of `pool_size` headless `opencode serve` processes.

    Spreading concurrency across `pool_size` (e.g. 4) independent `opencode serve --pure`
    processes eliminates single-core Bun event-loop saturation while using only ~0.6 GB RAM per
    server (~2.4 GB total for 96–128 slots vs ~25+ GB for standalone `opencode run`).

    Sandbox & reliability guarantees:
    - Each server runs in its own isolated empty temp dir with
      `OPENCODE_CONFIG_CONTENT={"mcp":{},"plugin":[],"permission":"deny"}`.
    - Creates a fresh ephemeral session per request and deletes it immediately after response.
    - Supports native multimodal images via `file` data-URL parts.
    - Full jittered exponential backoff, progressive timeouts, AIMD `on_throttle` hook, and
      automatic server health-check/restart if any pool member exits unexpectedly.
    """

    def __init__(
        self,
        *,
        model: str = "opencode-go/deepseek-v4.1-flash",
        variant: str | None = None,
        api_key: str = "",
        opencode_bin: str = "opencode",
        timeout: int = 240,
        max_retries: int = 5,
        pool_size: int = 1,
        on_throttle: Callable[[str], None] | None = None,
    ) -> None:
        if "/" not in model:
            raise ValueError(f"OpenCodeServeClient model must be 'provider/model', got {model!r}")
        self.model = model
        self.provider_id, self.model_id = model.split("/", 1)
        self.variant = variant if variant and variant != "default" else None
        self.api_key = api_key
        self.opencode_bin = opencode_bin
        self.timeout = timeout
        self.max_retries = max_retries
        self.pool_size = max(1, int(pool_size))
        self.on_throttle = on_throttle
        self.name = f"opencode-serve:{model}"

        self._rr_lock = threading.Lock()
        self._rr_idx = 0
        self._slots: list[dict[str, Any]] = [
            {"lock": threading.Lock(), "proc": None, "port": 0, "work_dir": ""}
            for _ in range(self.pool_size)
        ]
        atexit.register(self.close)

    @staticmethod
    def _pick_free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    def _next_slot_idx(self) -> int:
        with self._rr_lock:
            idx = self._rr_idx % self.pool_size
            self._rr_idx += 1
            return idx

    def _ensure_slot_server(self, slot_idx: int) -> str:
        slot = self._slots[slot_idx]
        with slot["lock"]:
            proc = slot["proc"]
            if proc is not None and proc.poll() is None and slot["port"]:
                return f"http://127.0.0.1:{slot['port']}"
            self._stop_slot_locked(slot)
            port = self._pick_free_port()
            work_dir = tempfile.mkdtemp(prefix=f"oc_srv_p{slot_idx}_")
            exe = shutil.which(self.opencode_bin) or self.opencode_bin
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith("MINOSFT")}
            oc_cfg: dict[str, Any] = {"mcp": {}, "plugin": [], "permission": "deny"}
            if self.api_key:
                oc_cfg["provider"] = {self.provider_id: {"options": {"apiKey": self.api_key}}}
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(oc_cfg)
            proc = subprocess.Popen(
                [exe, "serve", "--pure", "--hostname", "127.0.0.1", "--port", str(port)],
                cwd=work_dir,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            slot["proc"] = proc
            slot["port"] = port
            slot["work_dir"] = work_dir
            base = f"http://127.0.0.1:{port}"
            for _ in range(80):
                if proc.poll() is not None:
                    raise RuntimeError(f"opencode serve[{slot_idx}] exited early with code {proc.returncode}")
                try:
                    with urllib.request.urlopen(f"{base}/session", timeout=1.5) as r:
                        if r.status == 200:
                            return base
                except Exception:
                    time.sleep(0.25)
            self._stop_slot_locked(slot)
            raise RuntimeError(f"opencode serve[{slot_idx}] did not become ready on {base} within 20s")

    @staticmethod
    def _stop_slot_locked(slot: dict[str, Any]) -> None:
        proc = slot.get("proc")
        if proc is not None:
            pid = proc.pid
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                    )
                else:
                    proc.terminate()
                    proc.wait(timeout=5)
            except Exception:
                pass
            slot["proc"] = None
            slot["port"] = 0
        wdir = slot.get("work_dir") or ""
        if wdir:
            shutil.rmtree(wdir, ignore_errors=True)
            slot["work_dir"] = ""

    def close(self) -> None:
        for slot in self._slots:
            with slot["lock"]:
                self._stop_slot_locked(slot)

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.4,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse:
        combined_prompt = (
            f"=== SYSTEM INSTRUCTIONS ===\n{system_prompt}\n\n"
            f"=== TASK ===\n{user_prompt}\n"
        )
        parts: list[dict[str, Any]] = []
        for p in images or []:
            if p.exists():
                mime, b64 = encode_image_b64(p)
                parts.append(
                    {
                        "type": "file",
                        "mime": mime,
                        "filename": p.name,
                        "url": f"data:{mime};base64,{b64}",
                    }
                )
        parts.append({"type": "text", "text": combined_prompt})

        t0 = time.monotonic()
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            attempt_timeout = min(600, self.timeout + attempt * 60)
            sid: str | None = None
            slot_idx = self._next_slot_idx()
            base = self._ensure_slot_server(slot_idx)
            try:
                req_s = urllib.request.Request(
                    f"{base}/session",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_s, timeout=20) as rs:
                    sid = json.loads(rs.read().decode("utf-8"))["id"]

                body: dict[str, Any] = {
                    "model": {"providerID": self.provider_id, "modelID": self.model_id},
                    "parts": parts,
                }
                if self.variant:
                    body["variant"] = self.variant
                req_m = urllib.request.Request(
                    f"{base}/session/{sid}/message",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_m, timeout=attempt_timeout) as rm:
                    data = json.loads(rm.read().decode("utf-8"))

                info = data.get("info") or {}
                err_obj = info.get("error")
                if err_obj:
                    raise RuntimeError(f"OpenCodeServeClient model error: {err_obj}")

                resp_parts = data.get("parts") or []
                texts = [str(pt.get("text") or "") for pt in resp_parts if pt.get("type") == "text"]
                reasonings = [str(pt.get("text") or "") for pt in resp_parts if pt.get("type") == "reasoning"]
                toks = info.get("tokens") or {}
                return ProviderResponse(
                    text="\n".join(texts).strip(),
                    reasoning="\n".join(reasonings).strip(),
                    stop_reason=str(info.get("finish") or "stop"),
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    input_tokens=int(toks.get("input") or 0),
                    output_tokens=int(toks.get("output") or 0),
                    reasoning_tokens=int(toks.get("reasoning") or 0),
                    cost_usd=round(float(info.get("cost") or 0.0), 6),
                    provider_name=self.name,
                    raw=info,
                )
            except (TimeoutError, socket.timeout) as exc:
                last_err = TimeoutError(f"OpenCodeServeClient timed out after {attempt_timeout}s")
                if self.on_throttle is not None:
                    self.on_throttle(f"timeout_{attempt_timeout}s")
                if attempt + 1 < self.max_retries:
                    time.sleep(random.uniform(0.6, 1.4) * min(60.0, 4.0 * (2**attempt)))
                    continue
                raise last_err from exc
            except urllib.error.HTTPError as exc:
                err_body = ""
                try:
                    err_body = exc.read().decode("utf-8", errors="replace")[:400]
                except Exception:
                    pass
                last_err = RuntimeError(f"OpenCodeServeClient HTTP {exc.code}: {err_body}")
                if exc.code in (429, 500, 502, 503, 504):
                    if self.on_throttle is not None:
                        self.on_throttle(f"http_{exc.code}")
                    if attempt + 1 < self.max_retries:
                        time.sleep(random.uniform(0.6, 1.4) * min(60.0, 4.0 * (2**attempt)))
                        continue
                raise last_err from exc
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                is_overload = any(
                    k in msg
                    for k in (
                        "429",
                        "rate",
                        "too many",
                        "timeout",
                        "timed out",
                        "overloaded",
                        "busy",
                        "500",
                        "502",
                        "503",
                        "504",
                        "isretryable",
                        "connection",
                        "econnreset",
                        "etimedout",
                        "socket",
                        "remotedisconnected",
                    )
                )
                if is_overload and self.on_throttle is not None:
                    self.on_throttle("serve_overload_or_timeout")
                if is_overload and attempt + 1 < self.max_retries:
                    time.sleep(random.uniform(0.6, 1.4) * min(60.0, 4.0 * (2**attempt)))
                    continue
                raise
            finally:
                if sid:
                    try:
                        urllib.request.urlopen(
                            urllib.request.Request(f"{base}/session/{sid}", method="DELETE"),
                            timeout=5,
                        ).read()
                    except Exception:
                        pass
        raise RuntimeError(f"OpenCodeServeClient exhausted retries: {last_err}")


class MockProvider:
    """Deterministic mock provider for offline tests and pipeline dry-runs."""

    def __init__(self, name: str, handler: Callable[..., str | ProviderResponse]) -> None:
        self.name = name
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        images: list[Path] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
    ) -> ProviderResponse:
        call = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "images": list(images or []),
            "json_schema": json_schema,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "reasoning_effort": reasoning_effort,
        }
        self.calls.append(call)
        res = self.handler(call)
        if isinstance(res, ProviderResponse):
            return res
        return ProviderResponse(text=str(res), latency_ms=1, provider_name=self.name)
