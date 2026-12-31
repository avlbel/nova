"""Small regressions for the A15.3 comparison and price gates."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/nested"


class Acceptance(unittest.TestCase):
    def run_script(self, text):
        sp.run([sys.executable, "-EBS", "-c", text], cwd=LAB, check=True, timeout=30)

    def test_incomplete_or_different_check(self):
        self.run_script("""
from cross import compare
expected = (0, 3, 2, "answers")
ok = (0, 3, 2, {b"a", b"b"}, "answers")
emit = (*ok[:-1], "code", "answers")
assert compare(0, emit, ok, ok, expected) == (ok[3], "code", "answers")
for idx, bad in enumerate((1, 2, 1, {b"a", b"c"}, "wrong")):
    row = (*ok[:idx], bad, *ok[idx+1:])
    for gcc, clang in ((ok, row), (row, ok), (row, row)):
        try:
            compare(0, emit, gcc, clang, expected)
        except ValueError:
            continue
        raise AssertionError((idx, gcc, clang))
try:
    compare(0, emit, ok, ok, (0, 3, 2, "wrong"))
except ValueError:
    pass
else:
    raise AssertionError("three matching commands cannot override the archive")
""")

    def test_cost_controls(self):
        self.run_script("""
from price import assess, schedule
from collections import Counter
counts = Counter((seed, cc, cmd, name, pair, order)
                 for seed, _, cc, cmd, name, pair, order in schedule())
assert len(counts) == 144 and set(counts.values()) == {64}
assert all((name == "large") == (pair == "BB") for _, _, _, name, pair, _ in counts)
def evaluate(pair, ab, ba, rss=100):
    rows = [("AB",100,ab,100,rss),("BA",100,ba,100,rss)]*64
    return assess(pair, rows)[1]
assert evaluate("AB",110,110,110) == []
assert evaluate("AA",105,105) == []
assert evaluate("BB",94,94) == ["noise"]
assert evaluate("AB",111,89) == ["AB"]
assert evaluate("AB",89,111) == ["BA"]
assert evaluate("AB",100,100,111) == ["rss"]
assert evaluate("AB",100,100,0) == ["missing"]
""")

    def test_activation(self):
        self.run_script("""
from stages import cases, digest
rows = list(cases())
assert len(rows) == len({digest(raw) for _, raw, _ in rows}) == 9
first = [states.split().index("00") for _, _, states in rows if "00" in states]
assert set(first) == {0, 1, 2, 3}
assert len(first) == 7
""")
