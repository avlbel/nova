"""Existing P3 exercises. Keep the public view independent of the hidden grader."""
import json
from pathlib import Path
from random import Random
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
from trials.pick import case as pick
from trials.weave import case as weave
from trials.pick.case import compact, digest

SEED = 201700
TASKS = "PW"


def assignments():
    rng = Random(SEED)
    cells = [dict(pair=p, order="PW" if p % 2 == 0 else "WP", focus=focus)
             for p in range(6) for focus in (False, True)]
    rng.shuffle(cells)
    return {f"s{i:02d}": row for i, row in enumerate(cells)}


def contract(m):
    if m == "P":
        checks = pick.contract("C")["checks"]
        for item in checks:
            item["hi"] = pick.limits("C")[item["entry"]]
    else:
        assert m == "W"
        checks = weave.contract("B")["checks"]
        for item in checks:
            if item["entry"] == "bond":
                item["hi"] = 8191
    return dict(checks=checks)


def initial(m, draft=False):
    if m == "P":
        return pick.branches("C", draft)
    assert m == "W"
    return weave.draft("B") if draft else weave.DATA["B"][0]


def source(m, code):
    if m == "P":
        pick.parse("C", code)
        return pick.module("C", code)
    assert m == "W"
    return weave.module("B", "mixed", code)


def revision(m, code):
    return [source(m, c).encode() for c in (initial(m), code)]


def read_log(path):
    if not path.exists():
        return []
    return [json.loads(row) for row in path.read_text().splitlines()]


def event(path, task, args, handler):
    start = time.time_ns()
    rows = read_log(path)
    text = handler(rows)
    row = dict(task=task, args=args, text=text, start_ns=start, end_ns=time.time_ns())
    with path.open("a") as out:
        print(json.dumps(row, ensure_ascii=False), file=out)
    print(text)
