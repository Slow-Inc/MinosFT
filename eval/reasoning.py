"""Reasoning problems with computed answers. EVAL and ANCHOR families do not overlap: anchors are training data."""
from __future__ import annotations

import datetime as dt
import itertools
import random
import re

Problem = dict[str, str]


def _knights(r: random.Random) -> Problem:
    names = r.sample(["Ann", "Bo", "Cy", "Di", "Ed"], 4)
    while True:  # claims about one person are symmetric, so at least one claim about the count is needed for one solution
        said = [(i, r.choice([j for j in range(4) if j != i]), r.choice([True, False])) for i in range(3)]
        least = r.randrange(1, 5)
        fits = [w for w in itertools.product([True, False], repeat=4)
                if all((w[j] == claim) == w[i] for i, j, claim in said) and (sum(w) >= least) == w[3]]
        if len(fits) == 1:
            break
    text = " ".join(f"{names[i]} says: \"{names[j]} is a {'knight' if c else 'knave'}.\"" for i, j, c in said)
    text += f" {names[3]} says: \"At least {least} of us four are knights.\""
    return {"prompt": f"Knights always tell the truth and knaves always lie. {text} How many of the four are knights?", "answer": str(sum(fits[0]))}


def _calendar(r: random.Random) -> Problem:
    start, days = dt.date(r.randrange(2001, 2030), r.randrange(1, 13), r.randrange(1, 29)), r.randrange(120, 900)
    return {"prompt": f"What is the date {days} days after {start.isoformat()}? Answer as YYYY-MM-DD.", "answer": (start + dt.timedelta(days)).isoformat()}


def _trace(r: random.Random) -> Problem:
    a, b, m, n = r.randrange(3, 30), r.randrange(2, 9), r.randrange(11, 60), r.randrange(6, 11)
    x = a
    for i in range(n):
        x = (x * b + i) % m if x % 2 else x // 2 + a
    return {"prompt": f"What does this print?\n\nx = {a}\nfor i in range({n}):\n    if x % 2:\n        x = (x * {b} + i) % {m}\n    else:\n        x = x // 2 + {a}\nprint(x)", "answer": str(x)}


def _knapsack(r: random.Random) -> Problem:
    items = [(r.randrange(2, 12), r.randrange(5, 40)) for _ in range(6)]
    cap = sum(w for w, _ in items) // 2
    best = max(sum(v for w, v in c) for k in range(7) for c in itertools.combinations(items, k) if sum(w for w, _ in c) <= cap)
    text = ", ".join(f"({w} kg, {v} coins)" for w, v in items)
    return {"prompt": f"A bag holds at most {cap} kg. The items are {text}. Each item can be taken once. What is the largest total value in coins?", "answer": str(best)}


def _prices(r: random.Random) -> Problem:
    x, y, a, b, c, d = r.randrange(5, 60), r.randrange(5, 60), *r.sample(range(2, 9), 2), *r.sample(range(2, 9), 2)
    if a * d == b * c:
        return _prices(r)
    return {"prompt": f"{a} pens and {b} books cost {a*x+b*y} baht. {c} pens and {d} books cost {c*x+d*y} baht. How much does one book cost, in baht?", "answer": str(y)}


def _tank(r: random.Random) -> Problem:
    t, fill, leak, start = r.randrange(9, 60), r.randrange(8, 25), r.randrange(2, 7), r.randrange(10, 90)
    return {"prompt": f"A tank holds {start} litres. Water flows in at {fill} litres a minute and leaks out at {leak} litres a minute. After how many minutes does it hold {start + t * (fill - leak)} litres?", "answer": str(t)}


def _count(r: random.Random) -> Problem:
    a, b, n = *r.sample([3, 4, 5, 6, 7, 9, 11], 2), r.randrange(200, 900)
    return {"prompt": f"How many integers from 1 to {n} are divisible by {a} or by {b}, but not by both?", "answer": str(sum((i % a == 0) != (i % b == 0) for i in range(1, n + 1)))}


def _order(r: random.Random) -> Problem:
    names = r.sample(["Fah", "Gus", "Hana", "Ivo", "June", "Kai"], 5)
    clues = [(i, j) for i, j in itertools.combinations(range(5), 2)]
    r.shuffle(clues)
    kept: list[tuple[int, int]] = []
    for c in clues:
        kept.append(c)
        if sum(all(p.index(i) < p.index(j) for i, j in kept) for p in itertools.permutations(range(5))) == 1:
            break
    r.shuffle(kept)
    at = r.randrange(5)
    text = " ".join(f"{names[i]} finished before {names[j]}." for i, j in kept)
    return {"prompt": f"Five people ran a race. {text} Who finished in place {at + 1}?", "answer": names[at]}


def _paths(r: random.Random) -> Problem:
    w, h = r.randrange(4, 7), r.randrange(4, 7)
    bad = (r.randrange(1, w - 1), r.randrange(1, h - 1))
    ways = {}
    for x in range(w):
        for y in range(h):
            ways[x, y] = 0 if (x, y) == bad else 1 if (x, y) == (0, 0) else ways.get((x - 1, y), 0) + ways.get((x, y - 1), 0)
    return {"prompt": f"A robot moves on a grid from (0, 0) to ({w-1}, {h-1}). Each step adds 1 to x or adds 1 to y. The cell {bad} is blocked. How many paths are there?", "answer": str(ways[w - 1, h - 1])}


def _bug(r: random.Random) -> Problem:
    n, k = r.randrange(12, 40), r.randrange(3, 7)
    got, want = sum(range(k, n, k)), sum(range(k, n + 1, k))
    if got == want:
        return _bug(r)
    return {"prompt": f"def total(n, k):\n    s = 0\n    for i in range(k, n, k):\n        s += i\n    return s\n\nThe function should add all multiples of k from k to n, including n. By how much is total({n - n % k}, {k}) too small?", "answer": str(n - n % k)}


EVAL = (_knights, _calendar, _trace, _knapsack)
ANCHOR = (_prices, _tank, _count, _order, _paths, _bug)


def problems(families: tuple, per_family: int, seed: int) -> list[Problem]:
    r = random.Random(seed)
    out = [{"id": f"{f.__name__[1:]}-{i}", **f(r)} for f in families for i in range(per_family)]
    return [p | {"prompt": p["prompt"] + "\n\nEnd with a line in the form \"Answer: <value>\"."} for p in out]


def is_right(text: str, answer: str) -> bool:
    """Only the line that starts with "Answer:" counts, so a remark after or before it changes nothing."""
    lines = re.findall(r"^\W*answer\W*:\s*(.*)$", text, re.IGNORECASE | re.MULTILINE)
    if not lines:
        return False
    given = re.sub(r"(?<=\d),(?=\d{3})", "", lines[-1])
    return re.search(rf"(?<![\w.-]){re.escape(answer)}(?![\w-]|\.\d)", given, re.IGNORECASE) is not None
