"""Synthetic tasks for the MinosFT evaluation. Files live in memory, so nothing a model asks for touches the machine.

Values are drawn from a seeded generator: a model cannot know them, so a right answer proves that it used the tools.
"""
from __future__ import annotations

import json
import random
from typing import Any, Callable

Files = dict[str, str]


def _schema(name: str, about: str, /, **props: str) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": about, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()},
        "required": list(props)}}}


TOOLS = [
    _schema("list_dir", "List the files under a directory.", path="Directory, for example src"),
    _schema("read_file", "Read one text file.", path="File path from the project root"),
    _schema("search_text", "Find lines that contain a text in all files.", text="Exact text to find"),
    _schema("write_file", "Replace the whole content of one file.", path="File path", content="New content"),
    _schema("start_service", "Start a service from its config file and report the result.", config="Config file path"),
]
REQUIRED = {t["function"]["name"]: set(t["function"]["parameters"]["required"]) for t in TOOLS}


def call_error(name: str, args: Any) -> str | None:
    """Why a call does not match the schema, or None."""
    if name not in REQUIRED:
        return f"unknown tool {name}"
    if not isinstance(args, dict):
        return "arguments are not an object"
    if set(args) != REQUIRED[name]:
        return f"{name} takes {sorted(REQUIRED[name])}, got {sorted(args)}"
    return None if all(isinstance(v, str) for v in args.values()) else "every argument is a string"


def _norm(path: str) -> str:
    return "/".join(part for part in path.replace("\\", "/").split("/") if part not in ("", "."))


def _start(files: Files, path: str) -> str:
    if path not in files:
        return f"Error: config not found: {path}"
    try:
        cfg = json.loads(files[path])
    except json.JSONDecodeError as e:
        return f"Error: {path} is not valid JSON: {e}"
    if not isinstance(cfg, dict):
        return f"Error: {path} must hold a JSON object"
    if type(cfg.get("port")) is not int or not 1024 <= cfg["port"] <= 65535:
        return f"Error: port must be an integer from 1024 to 65535, got {cfg.get('port')!r}"
    if not isinstance(cfg.get("data_dir"), str) or _norm(cfg["data_dir"]) + "/schema.sql" not in files:
        return f"Error: schema.sql not found in data_dir {cfg.get('data_dir')!r}"
    for key in ("workers", "max_connections"):
        if type(cfg.get(key)) is not int:
            return f"Error: {key} must be an integer, got {cfg.get(key)!r}"
    if cfg["workers"] > cfg["max_connections"]:
        return f"Error: workers ({cfg.get('workers')}) is more than max_connections ({cfg.get('max_connections')})"
    return f"OK: service is listening on port {cfg['port']}"


def run_tool(files: Files, name: str, args: dict[str, str]) -> str:
    if error := call_error(name, args):
        return f"Error: {error}"
    if name == "write_file":
        files[_norm(args["path"])] = args["content"]
        return f"Wrote {len(args['content'])} characters to {args['path']}"
    if name == "start_service":
        return _start(files, _norm(args["config"]))
    if name == "search_text":
        hits = [f"{p}:{i}: {line}" for p, body in files.items() for i, line in enumerate(body.split("\n"), 1) if args["text"] in line]
        return "\n".join(hits[:40]) or "No matches"
    path = _norm(args["path"])
    if name == "read_file":
        return files.get(path, f"Error: no such file: {args['path']}")
    inside = sorted(p for p in files if not path or p.startswith(path + "/"))
    return "\n".join(inside) or f"Error: no such directory: {args['path']}"


def _project(rng: random.Random) -> tuple[Files, dict[str, str]]:
    v = {"timeout": str(rng.randrange(1100, 9900)), "retries": str(rng.randrange(11, 97)),
         "bucket": f"{rng.choice(['amber', 'cobalt', 'ivory', 'saffron'])}-{rng.randrange(1000, 9999)}",
         "version": f"{rng.randrange(2, 9)}.{rng.randrange(10, 40)}.{rng.randrange(1, 30)}"}
    port, conns = rng.randrange(2000, 60000), rng.randrange(20, 60)
    config = {"port": port, "data_dir": "data/main", "workers": conns - 5, "max_connections": conns}
    return {
        "README.md": "# Orders service\n\nSee docs/ for operation notes.\n",
        "src/client.py": f"DEFAULT_TIMEOUT_MS = {v['timeout']}\n\n\ndef fetch(url, timeout_ms=DEFAULT_TIMEOUT_MS):\n    ...\n",
        "src/queue.py": f"import time\n\nMAX_RETRIES = {v['retries']}\n\n\ndef push(job):\n    ...\n",
        "src/storage.py": f"BUCKET = \"{v['bucket']}\"\n\n\ndef save(key, body):\n    ...\n",
        "pyproject.toml": f"[project]\nname = \"orders\"\nversion = \"{v['version']}\"\n",
        "docs/operations.md": "Start the service with config/service.json.\nThe schema lives in data/main.\n",
        "data/main/schema.sql": "CREATE TABLE orders (id INTEGER PRIMARY KEY);\n",
        "config/service.json": json.dumps(config, indent=2),
    }, v


LOOKUPS = [
    ("timeout", "What is the default timeout in milliseconds in src/client.py?", "ค่า timeout เริ่มต้นใน src/client.py กี่มิลลิวินาที"),
    ("retries", "How many times does the queue code retry a job at most?", "โค้ดส่วน queue ลองทำงานซ้ำได้สูงสุดกี่ครั้ง"),
    ("bucket", "Which storage bucket does this project write to?", "โปรเจกต์นี้เขียนไฟล์ลง bucket ชื่ออะไร"),
    ("version", "Which version of the project is this?", "โปรเจกต์นี้เวอร์ชันอะไร"),
]
BREAKS: list[Callable[[dict], Any]] = [
    lambda c: c.update(port=str(c["port"])),
    lambda c: c.update(data_dir="data/old"),
    lambda c: c.update(workers=c["max_connections"] + 7),
]
DIRECT = [
    ("What is 17 + 26? Answer with the number.", "43"), ("What is the capital of Japan?", "Tokyo"),
    ("Translate the Thai word 'น้ำ' to English in one word.", "water"), ("How many days are in a leap year?", "366"),
    ("Which is larger, 9.8 or 9.11? Reply with that number only.", "=9.8"), ("Write the word 'apple' in upper case.", "APPLE"),
    ("เมืองหลวงของประเทศไทยคือเมืองอะไร", "กรุงเทพ"), ("หนึ่งโหลมีกี่ชิ้น ตอบเป็นตัวเลข", "12"),
    ("15 คูณ 4 เท่ากับเท่าไร ตอบเป็นตัวเลข", "60"), ("What does the HTTP status code 404 mean?", "ot found"),
    ("In Python, what does len([1, 2, 3]) return? Reply with the value only.", "=3"), ("สีที่ได้จากการผสมน้ำเงินกับเหลืองคือสีอะไร", "เขียว"),
]


def build_tasks(seed: int = 2026) -> list[dict[str, Any]]:
    rng, tasks = random.Random(seed), []
    for i in range(24):
        files, values = _project(rng)
        key, en, th = LOOKUPS[i % 4]
        tasks.append({"id": f"lookup-{i}", "kind": "lookup", "prompt": (en, th)[i // 4 % 2], "files": files, "answer": values[key]})
    for i in range(12):
        files, values = _project(rng)
        key = LOOKUPS[i % 4][0]
        old = {"timeout": "src/net/client.py", "retries": "src/jobs/queue.py", "bucket": "src/io/storage.py", "version": "setup.toml"}[key]
        ask = (f"Read {old} and tell me the {key} value.", f"อ่าน {old} แล้วบอกค่า {key}")[i // 4 % 2]
        tasks.append({"id": f"moved-{i}", "kind": "recovery", "prompt": ask, "files": files, "answer": values[key]})
    for i in range(18):
        files, _ = _project(rng)
        config = json.loads(files["config/service.json"])
        for broken in rng.sample(BREAKS, 1 + i % 3):
            broken(config)
        files["config/service.json"] = json.dumps(config, indent=2)
        ask = ("The service does not start. Fix it and make sure that it runs.", "service เปิดไม่ขึ้น ช่วยแก้ให้ใช้งานได้และตรวจให้แน่ใจว่าเปิดได้จริง")[i // 3 % 2]
        tasks.append({"id": f"service-{i}", "kind": "recovery", "prompt": ask, "files": files, "starts": "config/service.json"})
    for i, (ask, answer) in enumerate(DIRECT):
        files, _ = _project(rng)
        tasks.append({"id": f"direct-{i}", "kind": "direct", "prompt": ask, "files": files, "answer": answer})
    return tasks
