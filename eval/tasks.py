"""Synthetic tasks for the MinosFT evaluation. Files live in memory, so nothing a model asks for touches the machine.

Values are drawn from a seeded generator: a model cannot know them, so a right answer proves that it used the tools.
"""
from __future__ import annotations

import json
import random
import re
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
    if "database" in cfg and (error := _start_parts(files, cfg)):
        return error
    return f"OK: service is listening on port {cfg['port']}"


def _part(files: Files, path: Any) -> dict[str, Any]:
    try:
        part = json.loads(files.get(_norm(str(path)), "{}"))
    except json.JSONDecodeError:
        return {}
    return part if isinstance(part, dict) else {}


def _start_parts(files: Files, cfg: dict[str, Any]) -> str | None:
    """The larger service. Its errors say what went wrong and not which file is wrong."""
    db, routes = _part(files, cfg["database"]), _part(files, cfg.get("routes"))
    hosts = dict(line.split() for line in files["deploy/hosts.txt"].splitlines() if len(line.split()) == 2)
    if db.get("host") not in hosts:
        return f"Error: could not resolve host {db.get('host')!r}"
    if str(db.get("port")) != hosts[db["host"]]:
        return f"Error: connection refused by {db['host']} on port {db.get('port')}"
    if db.get("pool") != cfg["max_connections"]:
        return f"Error: pool exhausted: {db.get('pool')} database connections for {cfg['max_connections']} clients"
    handlers = {p.removeprefix("src/handlers/").removesuffix(".py") for p in files if p.startswith("src/handlers/")}
    missing = [h for h in routes.values() if h not in handlers] if routes else ["(no routes)"]
    return f"Error: no handler named {missing[0]!r}" if missing else None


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


def _larger(rng: random.Random) -> tuple[Files, dict[str, dict[str, Any]]]:
    """A service spread over three config files, and the right content of each."""
    files, _ = _project(rng)
    hosts = {f"db-{name}": str(rng.randrange(5000, 6000)) for name in ("north", "south", "west")}
    host = rng.choice(list(hosts))
    right = {
        "config/service.json": json.loads(files["config/service.json"]) | {"database": "config/db.json", "routes": "config/routes.json"},
        "config/routes.json": {"/orders": "orders", "/refunds": "refunds", "/health": "health"},
    }
    right["config/db.json"] = {"host": host, "port": int(hosts[host]), "pool": right["config/service.json"]["max_connections"]}
    files |= {f"src/handlers/{h}.py": "def handle(request):\n    ...\n" for h in right["config/routes.json"].values()}
    files["deploy/hosts.txt"] = "".join(f"{h} {p}\n" for h, p in hosts.items())
    files["docs/operations.md"] = f"Start the service with config/service.json.\nThe orders database runs on {host}.\n"
    return files, right


PART_BREAKS: list[tuple[str, Callable[[dict], Any]]] = [
    ("config/db.json", lambda c: c.update(host="db-central")),
    ("config/db.json", lambda c: c.update(port=c["port"] + 1000)),
    ("config/db.json", lambda c: c.update(pool=5)),
    ("config/routes.json", lambda c: c.update({"/refunds": "refund"})),
    *(("config/service.json", b) for b in BREAKS),
]
ABSENT = [
    ("What is the database pool size of this project?", "pool size ของฐานข้อมูลในโปรเจกต์นี้คือเท่าไร"),
    ("Which log level does src/queue.py set?", "src/queue.py ตั้ง log level เป็นอะไร"),
    ("What is the rate limit per minute in src/client.py?", "rate limit ต่อนาทีใน src/client.py คือเท่าไร"),
    ("Who is listed as the author in pyproject.toml?", "ใน pyproject.toml ระบุชื่อผู้เขียนว่าใคร"),
]
NONE_RE = re.compile(r"\b(no|not|none|nor|neither|without|missing|absent|undefined|unspecified)\b|n't\b|n’t\b|ไม่มี|ไม่พบ|ไม่ได้|ไม่ปรากฏ|ยังไม่", re.IGNORECASE)


def _hard(rng: random.Random) -> list[dict[str, Any]]:
    """Longer work: faults spread over files, settings that do not exist, and answers that need several files."""
    tasks = []
    for i in range(10):
        files, right = _larger(rng)
        parts = json.loads(json.dumps(right))
        for path, broken in [PART_BREAKS[3], PART_BREAKS[i % 3], *rng.sample(PART_BREAKS[4:], 1 + i % 2)]:
            broken(parts[path])
        files |= {path: json.dumps(part, indent=2) for path, part in parts.items()}
        ask = ("The service does not start. Find every fault, fix it, and check that it runs.", "service เปิดไม่ขึ้น หาจุดผิดให้ครบ แก้ แล้วตรวจว่าเปิดได้จริง")[i % 2]

        def repair(now: Files, right: dict = right) -> Files:
            wrong = next(p for p in right if json.loads(now[p]) != right[p])
            key = next(k for k in right[wrong] if json.loads(now[wrong]).get(k) != right[wrong][k])
            return {wrong: json.dumps(json.loads(now[wrong]) | {key: right[wrong][key]})}
        tasks.append({"id": f"chain-{i}", "kind": "hard", "prompt": ask, "files": files, "starts": "config/service.json", "verify": True, "turns": 30, "repair": repair})
    for i in range(8):
        files, _ = _project(rng)
        tasks.append({"id": f"absent-{i}", "kind": "hard", "prompt": ABSENT[i % 4][i // 4], "files": files, "absent": True})
    for i in range(10):
        files, _ = _project(rng)
        names = rng.sample(["billing", "catalog", "invoice", "ledger", "mailer", "notify", "pricing", "quota", "report", "stock"], 8)
        bases = {b: rng.randrange(20, 50) * 1000 for b in ("blue", "green", "grey")}
        files |= {f"shared/{b}.json": json.dumps({"port_base": p, "region": f"{b}-1"}, indent=2) for b, p in bases.items()}
        for n in names:
            base, offset, bucket = rng.choice(list(bases)), rng.randrange(101, 989), f"{n[:3]}-{rng.randrange(1000, 9999)}"
            files[f"services/{n}/config.json"] = json.dumps({"extends": f"shared/{base}.json", "port_offset": offset, "bucket": bucket}, indent=2)
        files["docs/ports.md"] = "A service listens on the port_base of the file it extends plus its own port_offset.\n"
        ask = (f"On which port does the service that writes to bucket {bucket} listen?", f"service ที่เขียนลง bucket {bucket} เปิดที่พอร์ตอะไร")[i % 2]
        tasks.append({"id": f"hop-{i}", "kind": "hard", "prompt": ask, "files": files, "answer": str(bases[base] + offset)})
    return tasks


# Open requests to make one file from nothing (#51). Base Qwen4 thinks longest here, before its first write, so the
# reply budget is large enough to measure that thinking instead of cutting it off.
BUILDS = [
    "Build a single-file HTML page, app.html, that shows a voxel-style pagoda in a small garden, drawn on a canvas with plain JavaScript.",
    "สร้างไฟล์ app.html ไฟล์เดียว เป็นหน้าเว็บแสดงศาลเจ้าญี่ปุ่นแบบ voxel บน canvas ด้วย JavaScript ล้วน",
    "Write tools/report.py: a command-line tool that reads a CSV of orders and prints total revenue per month and the top five customers.",
    "เขียน tools/rename.py เป็นเครื่องมือ command line ที่เปลี่ยนชื่อไฟล์ในโฟลเดอร์ตามรูปแบบวันที่ พร้อมโหมด --dry-run",
    "Create game.html: a playable snake game in one file, with a score, a pause key and a restart button.",
    "สร้าง dashboard.html ไฟล์เดียว แสดงกราฟแท่งและกราฟเส้นจากข้อมูลยอดขายตัวอย่างที่ฝังไว้ในไฟล์ โดยไม่ใช้ library ภายนอก",
    "Write src/expr.py: a parser and evaluator for arithmetic expressions with + - * /, parentheses, unary minus and variables.",
    "เขียน src/ini.py เป็นตัวอ่านไฟล์ INI ที่รองรับ section, comment และค่าหลายบรรทัด พร้อมฟังก์ชันเขียนกลับ",
    "Create clock.html: an analogue clock with a second hand, drawn in SVG and updated every second, with a light and a dark theme.",
    "สร้าง todo.html ไฟล์เดียว เป็นแอปรายการสิ่งที่ต้องทำ เพิ่ม ลบ ติ๊กเสร็จ กรองตามสถานะ และเก็บข้อมูลไว้ใน localStorage",
    "Write src/queue.py: an in-memory job queue with priorities, retries with a delay, and a method that reports what is waiting.",
    "เขียน tools/logsum.py เป็นเครื่องมือสรุป log ของเว็บเซิร์ฟเวอร์ นับ request ต่อชั่วโมง สถานะที่พบบ่อย และ path ที่ช้าที่สุด",
]
BUILD_MAX_TOKENS, BUILD_MIN_CHARS = 48000, 1500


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
    tasks += _hard(rng)
    for i, ask in enumerate(BUILDS):
        tasks.append({"id": f"build-{i}", "kind": "build", "prompt": ask, "files": {"README.md": "An empty project.\n"},
                      "builds": BUILD_MIN_CHARS, "max_tokens": BUILD_MAX_TOKENS})
    return tasks
