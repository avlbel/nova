"""Build comparison. Check balanced permutations, tail rank and corrupt records."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/clients"


class BuildComparison(unittest.TestCase):
    def script(self, code):
        sp.run([sys.executable, "-EBS", "-c", code], cwd=LAB, check=True, timeout=30)

    def test_schedule(self):
        self.script("""
from collections import Counter
from wc_build import NAMES, SEEDS, p95, schedule
assert len(list(schedule())) == 72
for seed in SEEDS:
    orders = Counter(tuple(t for s, i, _, t in schedule() if s == seed and i == n)
                     for n in range(12))
    assert len(orders) == 6 and all(sorted(p) == sorted(NAMES) and count == 2
                                    for p, count in orders.items())
assert p95(list(range(24, 0, -1))) == 23 and p95(list(range(1, 21))) == 19
""")

    def test_boundary(self):
        self.script("""
from wc_build import PROBE, expected, SOURCES, baselines, NAMES
assert expected("wc", PROBE) == b"1 2 4102\\n"
assert set(baselines()) == set(NAMES)
assert SOURCES["task.go"] == b"package main\\nconst task = 4\\nconst block = 4096\\n"
""")
