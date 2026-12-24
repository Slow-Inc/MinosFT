"""Judge a trained model against the base with the eight criteria of issue 16.

    python -m eval.judge base.json trained.json
    python -m eval.judge base1.json,base2.json trained1.json,trained2.json    (each side's runs are averaged)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

KINDS = ("lookup", "recovery", "hard", "direct", "reasoning", "replay")


def mean(runs: list[Any]) -> Any:
    """One run whose every number is the average over `runs`."""
    if isinstance(runs[0], dict):
        return {k: mean([r[k] for r in runs]) for k in runs[0]}
    return round(sum(runs) / len(runs), 4)


def judge(base: dict[str, Any], new: dict[str, Any]) -> dict[int, tuple[bool, str]]:
    """Criterion number -> (passed, the two numbers behind it)."""
    builds = [r.get("build", {}).get("n") for r in (base, new)]  # not judged, but counted in cut_off, cjk and schema_valid
    if any(base[k]["n"] != new[k]["n"] for k in KINDS) or builds[0] != builds[1]:
        raise SystemExit("the two runs do not cover the same items")
    passed = lambda run, *kinds: sum(run[k]["passed"] for k in kinds)
    tasks, tool = [passed(r, "lookup", "recovery") for r in (base, new)], [r["replay"]["same_tool"] for r in (base, new)]
    think = [sum(r[k]["thinking_chars"] for k in ("lookup", "recovery", "hard")) for r in (base, new)]
    long = [r["replay"]["long_thinking"] for r in (base, new)]
    reasoning, direct, kind_of_action, hard = ([passed(r, kind) for r in (base, new)] for kind in ("reasoning", "direct", "replay", "hard"))
    valid = [r["schema_valid"] for r in (base, new)]
    bad = [(r["cut_off"], r["cjk"]) for r in (base, new)]
    checks = {
        1: (tasks[1] >= tasks[0], f"lookup and recovery passed {tasks}"),
        2: (tool[1] >= (tool[0] if tool[0] >= 95 else tool[0] + 5) and kind_of_action[1] >= kind_of_action[0],
            f"same tool as the teacher, % {tool}; tool or text as the teacher {kind_of_action}"),
        3: (think[1] <= 1.2 * think[0] and long[1] <= long[0], f"thinking characters in tool tasks {think}; replies that think too long {long}"),
        4: (reasoning[1] >= reasoning[0] - 2, f"reasoning right {reasoning}"),
        5: (direct[1] >= direct[0] - 1, f"direct questions passed {direct}"),
        6: (valid[1] >= 0.98 and round(valid[0] - valid[1], 4) <= 0.01, f"calls that match the schema {valid}"),
        7: (bad[1][0] <= bad[0][0] and bad[1][1] <= bad[0][1], f"(cut off, Chinese characters) {bad}"),
        8: (hard[1] >= (hard[0] if hard[0] >= 26 else hard[0] + 3), f"hard tasks passed {hard}"),
    }
    return checks


if __name__ == "__main__":
    results = judge(*(mean([json.loads(Path(p).read_text(encoding="utf-8")) for p in side.split(",")]) for side in sys.argv[1:3]))
    for number, (ok, numbers) in results.items():
        print(number, "PASS" if ok else "FAIL", numbers)
    sys.exit(not all(ok for ok, _ in results.values()))
