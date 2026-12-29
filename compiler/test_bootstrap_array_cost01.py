"""Synthetic controls for the B4 remove/truncate process comparison."""
import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ArrayCost(TestCase):
    def run_script(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=LIB, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_schedule_and_replay(self):
        self.run_script(r"""
from array_cost import FIELDS, SEEDS, schedule, read_rows
from collections import Counter

assert tuple(SEEDS.values()) == (28231, 28232)
for seed in SEEDS.values():
    keys = list(schedule(seed))
    assert Counter(k[0] for k in keys) == {i: 140 for i in range(128)}
    counts = Counter(k[1:] for k in keys)
    assert len(counts) == 52 * 4 + 36
    assert all(n == (128 if k[-1] == "B" else 64) for k, n in counts.items())
    rows = [FIELDS]
    for key in keys:
        values = ["", "8", "", "0"] if key[-1] == "B" else ["9", "8", "99", "100"]
        rows.append([*map(str, key), *values])
    groups = read_rows(iter(rows), seed)
    assert len(groups) == 140 and all(len(r) == 128 for r in groups.values())

def reject(bad, expected=seed):
    try:
        read_rows(iter(bad), expected)
    except (AssertionError, ValueError):
        return
    raise AssertionError("accepted corrupt rows")

reject(rows, 28231)
reject(rows[:-1])
reject(rows + [rows[-1]])
reject([FIELDS, rows[2], rows[1], *rows[3:]])
for i, value in ((-3, "0"), (-1, "-1"), (3, "wrong kit")):
    row = rows[1].copy()
    row[i] = value
    reject([FIELDS, row, *rows[2:]])
i = next(i for i, row in enumerate(rows) if row[5] == "B")
row = rows[i].copy()
row[6] = "9"
reject([*rows[:i], row, *rows[i+1:]])
""")

    def test_gates_and_missing_rss(self):
        self.run_script(r"""
from array_cost import assess

def pairs(ab=110, ba=110, rss=1100):
    return [("AB", 100, ab, 1000, rss), ("BA", 100, ba, 1000, rss)] * 64

control = pairs(95, 95)
assert assess(pairs(), control)[1] == "pass"
assert assess(pairs(), pairs(105, 105))[1] == "pass"
assert assess(pairs(), pairs(90, 110))[1] == "pass"
for ab, ba, reason in ((111, 109, "AB"), (109, 111, "BA"), (111, 111, "ratio")):
    assert reason in assess(pairs(ab, ba), control)[1]
for v in (94, 106):
    assert "noise" in assess(pairs(), pairs(v, v))[1]
assert assess(pairs(rss=1101), control)[1] == "RSS_ratio"
# Median of paired ratios for time, ratio of separate medians for RSS.
values = [(100, 100), (100, 100), (100, 200), (200, 200)]
mixed = [(order, x, y, x, y) for x, y in values for order in ("AB", "BA")] * 16
m, gate = assess(mixed, control)
assert m["ratio"] == 1 and m["RSS_ratio"] == 1.5 and gate == "RSS_ratio"
for v, gate in ((0, "missing_RSS"), (65536, "pass"), (65537, "peak")):
    bad = control.copy()
    bad[0] = ("AB", 100, 95, 1000, v)
    assert assess(pairs(), bad)[1] == gate
    assert assess(bad, control)[1] == gate

small = [("B", None, 7, None, 0)] * 128
m, gate = assess(small)
assert gate == "pass" and m["B_KiB"] is None and m["missing_B"] == 128
small[0] = ("B", None, 9, None, 500)
m, gate = assess(small)
assert m["B_ns"] == 7 and m["B_KiB"] == 500 and m["missing_B"] == 127
small[1] = ("B", None, 9, None, 65537)
assert assess(small)[1] == "peak"
""")

    def test_logical_sides_and_answers(self):
        self.run_script(r"""
import array_cost as a
from pathlib import Path

seen = []
reply = (0, b"C", b"")
def sample(root, exe, src, args):
    assert args == ("--diagnostics=json",)
    seen.append(exe.parts[0])
    return len(seen), 10 * len(seen), reply
a.sample = sample

def point(pair, order):
    seen.clear()
    name = "scores" if pair == "single" else "parser"
    key = 0, "emit", name, "owner-gcc", pair, order
    paths = {("emit", name): (None, (a.FLAG,))}
    replies = {("owner", "emit", name): (0, b"C", b"")}
    return a.measure(None, {k: Path(k) for k in "AB"}, paths, replies, key)[6:]

assert point("array", "BA") == (2, 1, 20, 10) and seen == ["B", "A"]
assert point("control", "BA") == (2, 1, 20, 10) and seen == ["A", "A"]
assert point("single", "B") == (None, 1, None, 10) and seen == ["B"]
reply = (0, b"changed", b"")
try:
    point("array", "AB")
except AssertionError:
    pass
else:
    raise AssertionError("accepted changed output")
""")
