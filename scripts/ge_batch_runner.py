"""Zero-LLM-token multi-slot batch runner for Gemini Enterprise via `browse` CLI.

Runs large prompt batches against Gemini Enterprise (`vertexaisearch.cloud.google`) without
manual OpenCode Browser management or LLM orchestration tokens.

Features:
- Accepts a single `.jsonl` or `.json` batch file of prompts:
    Standard mode:  {"id": "p001", "prompt": "...", "model": "Gemini Neon"}
    JSON-item mode: {"id": "b001", "prompt_prefix": "...", "items": [...], "model": "Gemini Neon"}
- Built-in multi-slot parallel execution (`--slots 4`) with automatic round-robin sharding.
- Resume by default (skips any job whose reply file already exists in `--out-dir/replies/`).
- Short (<45s) `browse execute` slices + `snapshot({interactive:true})` + `ref(...)` (no CDP hangs).
- DOM-driven completion detection (`Stop` / `Working on it` / `Copy response` / streaming growth).
- Guardrail/refusal detection, rate-limit exponential backoff, periodic chat refresh,
  optional recursive binary split + stray-quote JSON recovery for JSON-array batches,
  and unhandled alert logging (`<out-dir>/alerts.jsonl`).

Usage:
    $env:GEMINI_ENTERPRISE_URL = "https://vertexaisearch.cloud.google/us/home/cid/..."
    python scripts/ge_batch_runner.py --input prompts.jsonl --out-dir data/interim/my_run --slots 4
    python scripts/ge_batch_runner.py --input prompts.jsonl --out-dir data/interim/my_run --status
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

TEMP_DIR = Path(tempfile.gettempdir())

REFUSAL_RE = re.compile(
    r"(?:i cannot|i can't|i'm unable|i am unable|cannot fulfill|cannot assist|can't assist|"
    r"cannot help|can't help|cannot reply|security policy violation|content policy|safety guidelines|"
    r"something went wrong|unable to process|request was blocked|violates? (?:our|the) policy|"
    r"ไม่สามารถดำเนินการ|ไม่สามารถช่วย)",
    re.I,
)
RATE_LIMIT_RE = re.compile(
    r"(?:too many requests|rate limit|quota exceeded|429|try again later|temporarily unavailable)",
    re.I,
)


def resolve_url(cli_url: str | None) -> str:
    url = (cli_url or os.environ.get("GEMINI_ENTERPRISE_URL") or "").strip()
    if not url:
        raise ValueError(
            "Gemini Enterprise URL is required. Pass --url or set GEMINI_ENTERPRISE_URL."
        )
    return url


def origin_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def load_jobs(path: Path, default_model: str = "Gemini Neon") -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if path.suffix.lower() == ".json" or raw.startswith("["):
        rows = json.loads(raw)
        if not isinstance(rows, list):
            raise ValueError(f"{path} must contain a JSON array or JSONL records.")
    else:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]

    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Job #{idx} in {path} is not a JSON object.")
        jid = str(row.get("id") or f"job_{idx:04d}").strip()
        if jid in seen:
            raise ValueError(f"Duplicate job id {jid!r} in {path}.")
        seen.add(jid)
        if "prompt" not in row and "items" not in row:
            raise ValueError(f"Job {jid!r} must have either 'prompt' or 'items'.")
        job = dict(row)
        job["id"] = jid
        job["model"] = str(row.get("model") or default_model).strip()
        jobs.append(job)
    return jobs


def safe_filename(job_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", job_id)


def reply_path(replies_dir: Path, job: dict[str, Any]) -> Path:
    ext = ".json" if "items" in job else ".txt"
    return replies_dir / f"{safe_filename(job['id'])}{ext}"


def filter_pending(jobs: list[dict[str, Any]], replies_dir: Path, force: bool = False) -> list[dict[str, Any]]:
    if force:
        return list(jobs)
    return [j for j in jobs if not reply_path(replies_dir, j).exists()]


def shard_jobs(jobs: list[dict[str, Any]], slots: int) -> list[list[dict[str, Any]]]:
    n = max(1, min(slots, len(jobs))) if jobs else 0
    shards: list[list[dict[str, Any]]] = [[] for _ in range(n)]
    for i, job in enumerate(jobs):
        shards[i % n].append(job)
    return shards


def _unescape_json_str(s: str) -> str:
    return (
        s.replace(r'\"', '"')
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
        .replace(r"\r", "\r")
        .replace(r"\\", "\\")
    )


def parse_json_array(
    raw: str,
    key_field: str = "tool_call_id",
    value_field: str = "translated_thinking",
) -> tuple[bool, str, list[dict[str, Any]]]:
    if not raw:
        return False, "empty", []
    key_token = f'"{key_field}"'
    if RATE_LIMIT_RE.search(raw) and key_token not in raw:
        return False, "rate_limit", []
    start_re = re.compile(rf'\[\s*\{{\s*"{re.escape(key_field)}"')
    matches = list(start_re.finditer(raw))
    if not matches:
        kind = "refusal" if REFUSAL_RE.search(raw) else "no_json"
        return False, kind, []
    start = matches[-1].start()
    end = raw.rfind("]")
    snippet = raw[start : end + 1] if end > start else raw[start:]
    if end > start:
        try:
            rows = json.loads(snippet)
            if isinstance(rows, list):
                return True, "ok", rows
        except Exception:
            pass
    obj_re = re.compile(
        rf'\{{\s*"{re.escape(key_field)}"\s*:\s*"([^"]+)"\s*,\s*"{re.escape(value_field)}"\s*:\s*"(.*?)"\s*\}}(?=\s*(?:,\s*\{{|\]))',
        re.DOTALL,
    )
    recovered = [
        {key_field: m.group(1), value_field: _unescape_json_str(m.group(2))}
        for m in obj_re.finditer(snippet)
    ]
    if recovered:
        return True, "ok_recovered", recovered
    return False, "truncated", []


def log_alert(alerts_file: Path, tab_id: str, job_id: str, kind: str, detail: str) -> None:
    alerts_file.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "tab": tab_id,
        "job_id": job_id,
        "kind": kind,
        "detail": detail[:500],
    }
    with alerts_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run_browse(args: list[str], timeout: int = 90) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["browse", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def exec_js(tab_id: str, script_body: str, tag: str, timeout_ms: int = 45000) -> dict[str, Any]:
    sf = TEMP_DIR / f"ge_batch_step_{safe_filename(tab_id)}_{tag}.js"
    wrapped = (
        "const __res = await (async () => {\n"
        + script_body
        + "\n})();\n"
        "console.log('JSON_RESULT:' + JSON.stringify(__res));\n"
        "return __res;\n"
    )
    sf.write_text(wrapped, encoding="utf-8")
    res = run_browse(
        ["execute", "--tab", tab_id, "--file", str(sf), "--timeoutMs", str(timeout_ms)],
        timeout=max(60, timeout_ms // 1000 + 25),
    )
    combined = (res.stdout or "") + "\n" + (res.stderr or "")
    for line in reversed(combined.splitlines()):
        if "JSON_RESULT:" in line:
            idx = line.index("JSON_RESULT:") + len("JSON_RESULT:")
            return json.loads(line[idx:].strip())
    if res.returncode != 0:
        raise RuntimeError(f"browse execute ({tag}) failed: {(res.stderr or res.stdout).strip()[:400]}")
    raise RuntimeError(f"browse execute ({tag}) returned no JSON_RESULT: {combined.strip()[:400]}")


def list_tabs() -> list[dict[str, Any]]:
    res = run_browse(["tabs"], timeout=30)
    if res.returncode != 0:
        return []
    try:
        return json.loads(res.stdout).get("tabs", [])
    except Exception:
        return []


def ensure_tab(tab_id: str, home_url: str, group: str = "ge-batch") -> None:
    existing = [t for t in list_tabs() if t.get("id") == tab_id]
    if existing and not existing[0].get("busy"):
        return
    payload = json.dumps({
        "action": "new",
        "id": tab_id,
        "url": home_url,
        "allowedOrigins": [origin_of(home_url)],
        "keepOpen": True,
        "group": group,
    })
    for attempt in range(3):
        res = run_browse(["tabs", "--json", payload], timeout=60)
        if res.returncode == 0:
            time.sleep(5)
            return
        time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"Failed to open tab {tab_id}: {res.stderr or res.stdout}")


def close_tab(tab_id: str) -> None:
    payload = json.dumps({"action": "close", "tab": tab_id})
    run_browse(["tabs", "--json", payload], timeout=30)


class SlotRunner:
    def __init__(
        self,
        tab_id: str,
        home_url: str,
        model: str = "Gemini Neon",
        group: str = "ge-batch",
        max_turns_per_chat: int = 12,
        poll_interval_ms: int = 10000,
    ) -> None:
        self.tab_id = tab_id
        self.home_url = home_url
        self.model = model
        self.group = group
        self.max_turns_per_chat = max_turns_per_chat
        self.poll_interval_ms = poll_interval_ms
        self.turns_in_chat = 0
        self.active_model: str | None = None

    def ensure_model(self, model: str) -> None:
        js = f"""
        const TARGET = {json.dumps(model)};
        async function getLabel() {{
          return await page.evaluate(() => {{
            function all(root, acc=[]) {{ for (const el of root.querySelectorAll('*')) {{ acc.push(el); if (el.shadowRoot) all(el.shadowRoot, acc); }} return acc; }}
            const el = all(document).find(e => typeof e.className === 'string' && e.className.split(/\\s+/).includes('model-selector-label'));
            return el ? el.textContent.trim() : '';
          }});
        }}
        let label = await getLabel();
        for (let i = 0; i < 3 && label !== TARGET; i++) {{
          let s = await snapshot({{interactive: true}});
          let m = s.match(/button "Choose model" \\[ref=(e\\d+)[^\\]]*\\]/);
          if (m) {{
            await ref(m[1]).click();
            await page.waitForTimeout(600);
            s = await snapshot({{interactive: true}});
            const esc = TARGET.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&');
            let n = s.match(new RegExp('menuitem "' + esc + '" \\\\[ref=(e\\\\d+)[^\\\\]]*\\\\]'));
            if (n) {{
              await ref(n[1]).click();
              await page.waitForTimeout(700);
            }}
          }}
          label = await getLabel();
        }}
        return {{ ok: label === TARGET, label }};
        """
        r = exec_js(self.tab_id, js, "ensure_model")
        if not r.get("ok"):
            raise RuntimeError(f"Model selection failed for {model!r}: got {r.get('label')!r}")
        self.active_model = model

    def reset_chat(self) -> None:
        ensure_tab(self.tab_id, self.home_url, group=self.group)
        js = f"""
        const HOME = {json.dumps(self.home_url)};
        let clicked = false;
        try {{
          const s = await snapshot({{interactive: true}});
          const m = s.match(/button "New chat" \\[ref=(e\\d+)[^\\]]*\\]/);
          if (m) {{
            await ref(m[1]).click();
            await page.waitForTimeout(3000);
            clicked = true;
          }}
        }} catch {{}}
        if (!clicked) {{
          await page.goto(HOME, {{ waitUntil: 'domcontentloaded', timeout: 30000 }});
          await page.waitForTimeout(4000);
        }}
        return {{ ok: true, clicked }};
        """
        exec_js(self.tab_id, js, "new_chat")
        self.turns_in_chat = 0
        self.active_model = None

    def send_prompt_and_read(self, prompt_text: str, model: str | None = None) -> str:
        target_model = model or self.model
        if self.turns_in_chat >= self.max_turns_per_chat:
            self.reset_chat()
        if self.turns_in_chat == 0 or self.active_model != target_model:
            self.ensure_model(target_model)

        pfile = f"ge_batch_prompt_{safe_filename(self.tab_id)}.txt"
        (TEMP_DIR / pfile).write_text(prompt_text, encoding="utf-8")
        probe_prefix = prompt_text[:80]

        send_js = f"""
        const prompt = await files.read({json.dumps(pfile)}, 'utf8');
        const beforeMd = await page.evaluate(() => {{
          function all(root, acc=[]) {{ for (const el of root.querySelectorAll('*')) {{ acc.push(el); if (el.shadowRoot) all(el.shadowRoot, acc); }} return acc; }}
          return all(document).filter(e => e.tagName === 'UCS-FAST-MARKDOWN').length;
        }});
        let s = await snapshot({{interactive: true}});
        const beforeCopy = (s.match(/button "Copy response"/g) || []).length;
        const m = s.match(/textbox "(?:Ask Gemini Enterprise|Ask a follow-up)" \\[ref=(e\\d+)[^\\]]*\\]/);
        if (!m) return {{ ok: false, error: 'textbox_not_found' }};
        await ref(m[1]).click();
        await ref(m[1]).fill(prompt);
        await page.waitForTimeout(400);
        s = await snapshot({{interactive: true}});
        const b = s.match(/button "Submit" \\[ref=(e\\d+)[^\\]]*\\]/);
        if (!b) return {{ ok: false, error: 'submit_not_found' }};
        await ref(b[1]).click();
        return {{ ok: true, beforeMd, beforeCopy }};
        """
        meta = exec_js(self.tab_id, send_js, "send")
        if not meta.get("ok"):
            raise RuntimeError(f"send_prompt failed: {meta}")
        self.turns_in_chat += 1
        before_md = int(meta["beforeMd"])
        before_copy = int(meta["beforeCopy"])

        prev_len = -1
        stable_ticks = 0
        for tick in range(36):
            wait_ms = max(self.poll_interval_ms, 12000) if tick == 0 else self.poll_interval_ms
            poll_js = f"""
            await page.waitForTimeout({wait_ms});
            const s = await snapshot({{interactive: true}});
            const waiting = s.includes('button "Stop"') || s.includes('Working on it');
            const copyCount = (s.match(/button "Copy response"/g) || []).length;
            const echoProbe = {json.dumps(probe_prefix)};
            const info = await page.evaluate((probe) => {{
              function all(root, acc=[]) {{ for (const el of root.querySelectorAll('*')) {{ acc.push(el); if (el.shadowRoot) all(el.shadowRoot, acc); }} return acc; }}
              const mds = all(document)
                .filter(e => e.tagName === 'UCS-FAST-MARKDOWN')
                .map(e => (e.shadowRoot ? e.shadowRoot.textContent : '').replace(/opens in a new tab/g, ''));
              const last = mds.length ? mds[mds.length - 1] : '';
              const tail = all(document)
                .filter(e => e.tagName === 'UCS-CONVERSATION' || e.tagName === 'UCS-RESPONSE-MESSAGE' || e.tagName === 'UCS-ERROR-MESSAGE')
                .map(e => (e.shadowRoot ? e.shadowRoot.textContent : e.textContent) || '')
                .join('\\n')
                .slice(-600);
              return {{ mdCount: mds.length, lastLen: last.length, isUserEcho: probe.length > 20 && last.includes(probe), tail }};
            }}, echoProbe);
            return {{ waiting, copyCount, ...info }};
            """
            st = exec_js(self.tab_id, poll_js, "poll", timeout_ms=45000)
            waiting = bool(st.get("waiting"))
            copy_done = int(st.get("copyCount", 0)) > before_copy and not waiting
            has_reply = int(st.get("mdCount", 0)) > before_md and not st.get("isUserEcho")
            cur_len = int(st.get("lastLen", 0))
            tail = st.get("tail", "")

            if has_reply:
                if cur_len != prev_len:
                    prev_len = cur_len
                    stable_ticks = 0
                    continue
                if copy_done or (not waiting and stable_ticks >= 1):
                    break
                stable_ticks += 1
                continue

            if not waiting:
                if REFUSAL_RE.search(tail) or RATE_LIMIT_RE.search(tail):
                    break
                if copy_done or stable_ticks >= 8:
                    break
                stable_ticks += 1
            else:
                stable_ticks = 0

        rfile = f"ge_batch_reply_{safe_filename(self.tab_id)}.txt"
        extract_js = f"""
        const echoProbe = {json.dumps(probe_prefix)};
        const out = await page.evaluate((probe) => {{
          function all(root, acc=[]) {{ for (const el of root.querySelectorAll('*')) {{ acc.push(el); if (el.shadowRoot) all(el.shadowRoot, acc); }} return acc; }}
          const mds = all(document)
            .filter(e => e.tagName === 'UCS-FAST-MARKDOWN')
            .map(e => (e.shadowRoot ? e.shadowRoot.textContent : '').replace(/opens in a new tab/g, ''));
          const last = mds.length ? mds[mds.length - 1] : '';
          const tail = all(document)
            .filter(e => e.tagName === 'UCS-CONVERSATION' || e.tagName === 'UCS-RESPONSE-MESSAGE' || e.tagName === 'UCS-ERROR-MESSAGE')
            .map(e => (e.shadowRoot ? e.shadowRoot.textContent : e.textContent) || '')
            .join('\\n')
            .slice(-800);
          const isEcho = probe.length > 20 && last.includes(probe);
          return {{ last: isEcho ? '' : last, tail }};
        }}, echoProbe);
        const text = out.last || out.tail || '';
        await files.write({json.dumps(rfile)}, text);
        return {{ len: text.length }};
        """
        exec_js(self.tab_id, extract_js, "extract")
        p = TEMP_DIR / rfile
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def run_text_prompt(self, prompt_text: str, model: str | None = None, max_retries: int = 3) -> tuple[str, str]:
        for attempt in range(max_retries):
            try:
                raw = self.send_prompt_and_read(prompt_text, model=model)
            except Exception as exc:
                if attempt + 1 < max_retries:
                    time.sleep(8 * (attempt + 1))
                    self.reset_chat()
                    continue
                raise exc
            if RATE_LIMIT_RE.search(raw) and len(raw) < 400:
                if attempt + 1 < max_retries:
                    time.sleep(15 * (2 ** attempt))
                    self.reset_chat()
                    continue
                return raw, "rate_limit"
            if not raw.strip():
                if attempt + 1 < max_retries:
                    self.reset_chat()
                    continue
                return "", "empty"
            if REFUSAL_RE.search(raw) and len(raw) < 500:
                self.reset_chat()
                return raw, "refusal"
            return raw, "ok"
        return "", "failed"

    def run_json_items_recursive(
        self,
        items: list[dict[str, Any]],
        prompt_prefix: str,
        key_field: str,
        value_field: str,
        skipped: list[dict[str, Any]],
        model: str | None = None,
        rate_retry: int = 0,
    ) -> list[dict[str, Any]]:
        prompt_text = prompt_prefix + json.dumps(items, ensure_ascii=False)
        try:
            raw = self.send_prompt_and_read(prompt_text, model=model)
            ok, kind, rows = parse_json_array(raw, key_field=key_field, value_field=value_field)
        except Exception as exc:
            if rate_retry < 2:
                time.sleep(8 * (rate_retry + 1))
                self.reset_chat()
                return self.run_json_items_recursive(
                    items, prompt_prefix, key_field, value_field, skipped, model=model, rate_retry=rate_retry + 1
                )
            ok, kind, rows = False, f"exception:{str(exc)[:80]}", []

        if kind == "rate_limit":
            if rate_retry < 3:
                time.sleep(15 * (2 ** rate_retry))
                self.reset_chat()
                return self.run_json_items_recursive(
                    items, prompt_prefix, key_field, value_field, skipped, model=model, rate_retry=rate_retry + 1
                )
            for x in items:
                skipped.append({key_field: x.get(key_field), "reason": "rate_limit"})
            return []

        if not ok:
            self.reset_chat()
            if len(items) <= 1:
                skipped.append({key_field: items[0].get(key_field), "reason": kind})
                return []
            mid = (len(items) + 1) // 2
            left = self.run_json_items_recursive(items[:mid], prompt_prefix, key_field, value_field, skipped, model=model)
            right = self.run_json_items_recursive(items[mid:], prompt_prefix, key_field, value_field, skipped, model=model)
            return left + right

        return rows


def run_worker(
    jobs: list[dict[str, Any]],
    out_dir: Path,
    tab_id: str,
    home_url: str,
    default_model: str,
    group: str,
    max_turns: int,
    poll_ms: int,
    chunk_size: int,
    key_field: str,
    value_field: str,
    keep_tabs: bool,
    force: bool,
) -> int:
    replies_dir = out_dir / "replies"
    meta_dir = out_dir / "meta"
    replies_dir.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)
    alerts_file = out_dir / "alerts.jsonl"

    pending = filter_pending(jobs, replies_dir, force=force)
    if not pending:
        print(f"[{tab_id}] Nothing pending.", flush=True)
        return 0

    ensure_tab(tab_id, home_url, group=group)
    runner = SlotRunner(
        tab_id=tab_id,
        home_url=home_url,
        model=default_model,
        group=group,
        max_turns_per_chat=max_turns,
        poll_interval_ms=poll_ms,
    )

    consecutive_errors = 0
    for idx, job in enumerate(pending, 1):
        jid = job["id"]
        rpath = reply_path(replies_dir, job)
        if not force and rpath.exists():
            continue
        t0 = time.time()
        print(f"[{tab_id}] [{idx}/{len(pending)}] Running {jid} ({job['model']})...", flush=True)
        try:
            if "items" in job:
                items = job["items"]
                prefix = str(job.get("prompt_prefix") or "")
                skipped: list[dict[str, Any]] = []
                done_rows: list[dict[str, Any]] = []
                for start_i in range(0, len(items), chunk_size):
                    sub = items[start_i : start_i + chunk_size]
                    done_rows.extend(
                        runner.run_json_items_recursive(
                            sub, prefix, key_field, value_field, skipped, model=job["model"]
                        )
                    )
                rpath.write_text(json.dumps(done_rows, ensure_ascii=False, indent=2), encoding="utf-8")
                status = "ok" if done_rows else "empty"
                meta = {
                    "id": jid,
                    "model": job["model"],
                    "status": status,
                    "accepted": len(done_rows),
                    "skipped": skipped,
                    "elapsed_s": round(time.time() - t0, 1),
                }
            else:
                text, status = runner.run_text_prompt(str(job["prompt"]), model=job["model"])
                if status in ("refusal", "rate_limit", "empty", "failed"):
                    log_alert(alerts_file, tab_id, jid, status, text[:300])
                rpath.write_text(text, encoding="utf-8")
                meta = {
                    "id": jid,
                    "model": job["model"],
                    "status": status,
                    "chars": len(text),
                    "elapsed_s": round(time.time() - t0, 1),
                }
            (meta_dir / f"{safe_filename(jid)}.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            consecutive_errors = 0
            print(f"[{tab_id}]   DONE {jid} ({meta['elapsed_s']}s) status={status}", flush=True)
        except Exception as exc:
            consecutive_errors += 1
            print(f"[{tab_id}]   ERROR {jid}: {exc}", flush=True)
            log_alert(alerts_file, tab_id, jid, "batch_error", str(exc))
            if consecutive_errors >= 3:
                log_alert(alerts_file, tab_id, jid, "stopped_3_consecutive_errors", "Stopped cleanly for inspection.")
                print(f"[{tab_id}]   3 consecutive errors — stopping cleanly.", flush=True)
                break
            close_tab(tab_id)
            time.sleep(4)
            ensure_tab(tab_id, home_url, group=group)
            runner = SlotRunner(
                tab_id=tab_id,
                home_url=home_url,
                model=default_model,
                group=group,
                max_turns_per_chat=max_turns,
                poll_interval_ms=poll_ms,
            )

    if not keep_tabs:
        close_tab(tab_id)
    return 0


def print_status(jobs: list[dict[str, Any]], out_dir: Path) -> None:
    replies_dir = out_dir / "replies"
    pending = filter_pending(jobs, replies_dir, force=False)
    alerts_file = out_dir / "alerts.jsonl"
    alerts = sum(1 for _ in alerts_file.open(encoding="utf-8")) if alerts_file.exists() else 0
    print(json.dumps({
        "total": len(jobs),
        "done": len(jobs) - len(pending),
        "pending": len(pending),
        "alerts": alerts,
        "next_pending": [j["id"] for j in pending[:10]],
    }, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Multi-slot Gemini Enterprise batch runner via browse CLI.")
    ap.add_argument("--input", required=True, type=Path, help="Path to prompts .jsonl or .json file.")
    ap.add_argument("--out-dir", required=True, type=Path, help="Output directory (replies/, meta/, alerts.jsonl).")
    ap.add_argument("--url", default=None, help="Gemini Enterprise URL (or set GEMINI_ENTERPRISE_URL env var).")
    ap.add_argument("--model", default="Gemini Neon", help="Default model label (e.g. 'Gemini Neon', 'Gemini Carbon').")
    ap.add_argument("--slots", type=int, default=4, help="Number of parallel Chrome tabs (recommended: 3-4).")
    ap.add_argument("--group", default="ge-batch", help="Chrome tab group name.")
    ap.add_argument("--max-turns", type=int, default=12, help="Turns per chat before opening a fresh chat.")
    ap.add_argument("--poll-ms", type=int, default=10000, help="DOM poll interval in milliseconds.")
    ap.add_argument("--chunk-size", type=int, default=20, help="Items per turn in JSON-item mode.")
    ap.add_argument("--key-field", default="tool_call_id", help="Key field for JSON-item mode.")
    ap.add_argument("--value-field", default="translated_thinking", help="Value field for JSON-item mode.")
    ap.add_argument("--keep-tabs", action="store_true", help="Keep Chrome tabs open after completion.")
    ap.add_argument("--force", action="store_true", help="Re-run even if reply file already exists.")
    ap.add_argument("--status", action="store_true", help="Print progress status JSON and exit.")
    ap.add_argument("--worker-shard", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--worker-total", type=int, default=None, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    jobs = load_jobs(args.input, default_model=args.model)
    if args.status:
        print_status(jobs, args.out_dir)
        return 0

    home_url = resolve_url(args.url)
    pending = filter_pending(jobs, args.out_dir / "replies", force=args.force)
    if not pending:
        print("All jobs already complete!")
        print_status(jobs, args.out_dir)
        return 0

    if args.worker_shard is not None:
        shards = shard_jobs(pending, args.worker_total or 1)
        my_jobs = shards[args.worker_shard] if args.worker_shard < len(shards) else []
        tab_id = f"{args.group}-s{args.worker_shard + 1}"
        return run_worker(
            my_jobs,
            args.out_dir,
            tab_id,
            home_url,
            args.model,
            args.group,
            args.max_turns,
            args.poll_ms,
            args.chunk_size,
            args.key_field,
            args.value_field,
            args.keep_tabs,
            args.force,
        )

    slots = max(1, min(args.slots, len(pending)))
    if slots == 1:
        return run_worker(
            pending,
            args.out_dir,
            f"{args.group}-s1",
            home_url,
            args.model,
            args.group,
            args.max_turns,
            args.poll_ms,
            args.chunk_size,
            args.key_field,
            args.value_field,
            args.keep_tabs,
            args.force,
        )

    print(f"Launching {slots} parallel slots for {len(pending)} pending jobs...", flush=True)
    procs: list[subprocess.Popen[bytes]] = []
    for idx in range(slots):
        cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--input", str(args.input),
            "--out-dir", str(args.out_dir),
            "--url", home_url,
            "--model", args.model,
            "--group", args.group,
            "--max-turns", str(args.max_turns),
            "--poll-ms", str(args.poll_ms),
            "--chunk-size", str(args.chunk_size),
            "--key-field", args.key_field,
            "--value-field", args.value_field,
            "--worker-shard", str(idx),
            "--worker-total", str(slots),
        ]
        if args.keep_tabs:
            cmd.append("--keep-tabs")
        if args.force:
            cmd.append("--force")
        procs.append(subprocess.Popen(cmd))
        if idx + 1 < slots:
            time.sleep(3)

    rc = 0
    for p in procs:
        code = p.wait()
        if code != 0:
            rc = code
    print_status(jobs, args.out_dir)
    return rc


if __name__ == "__main__":
    sys.exit(main())
