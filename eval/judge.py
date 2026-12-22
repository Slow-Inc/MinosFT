"""Judge a trained model against the base with the seven criteria of issue 16.

    python -m eval.judge base.json trained.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

KINDS = ("lookup", "recovery", "direct", "reasoning", "replay")


def judge(base: dict[str, Any], new: dict[str, Any]) -> dict[int, tuple[bool, str]]:
    """Criterion number -> (passed, the two numbers behind it)."""
    if any(base[k]["n"] != new[k]["n"] for k in KINDS):
        raise SystemExit("the two runs do not cover the same items")
    passed = lambda run, *kinds: sum(run[k]["passed"] for k in kinds)
    share = lambda run: 100 * passed(run, "replay") / run["replay"]["n"]
    tasks, replay = [passed(r, "lookup", "recovery") for r in (base, new)], [share(r) for r in (base, new)]
    think = [r["replay"]["median_thinking_chars"] for r in (base, new)]
    reasoning, direct = ([passed(r, kind) for r in (base, new)] for kind in ("reasoning", "direct"))
    valid = [r["schema_valid"] for r in (base, new)]
    bad = [(r["cut_off"], r["cjk"]) for r in (base, new)]
    checks = {
        1: (tasks[1] >= tasks[0], f"lookup and recovery passed {tasks}"),
        2: (replay[1] >= (replay[0] if replay[0] >= 95 else replay[0] + 5), f"same kind of next action, % {[round(x, 1) for x in replay]}"),
        3: (think[1] <= 0.8 * think[0], f"median thinking characters {think}"),
        4: (reasoning[1] >= reasoning[0] - 2, f"reasoning right {reasoning}"),
        5: (direct[1] >= direct[0] - 1, f"direct questions passed {direct}"),
        6: (valid[1] >= 0.98 and round(valid[0] - valid[1], 4) <= 0.01, f"calls that match the schema {valid}"),
        7: (bad[1][0] <= bad[0][0] and bad[1][1] <= bad[0][1], f"(cut off, Chinese characters) {bad}"),
    }
    return checks


if __name__ == "__main__":
    results = judge(*(json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3]))
    for number, (ok, numbers) in results.items():
        print(number, "PASS" if ok else "FAIL", numbers)
    sys.exit(not all(ok for ok, _ in results.values()))
