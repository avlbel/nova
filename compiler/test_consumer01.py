"""Small, isolated controls for the Nova consumer and paired scheduling."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

ROOT = Path(__file__).resolve().parent / "versus_c/consumer"


class ConsumerTests(unittest.TestCase):
    def execute(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=ROOT, timeout=60, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_applied_and_declined(self):
        report = self.execute("engine.py")
        self.assertEqual(report.count("'applied': True"), 4)
        self.assertIn("no eligible division", report)

    def test_paired_orders(self):
        self.execute("-c", """
from collections import Counter
import timed, price, waiting

def balance(seq, keys):
    counts = Counter(tuple(r[k] for k in keys) + (r["flip"],) for r in seq)
    assert counts and set(counts.values()) == {12}
    for key in counts:
        assert (*key[:-1], 1-key[-1]) in counts

for seed in price.SEEDS:
    balance(price.sequence(seed), ("task","phase","mode"))
for seed in timed.SEEDS:
    balance(timed.sequence(seed), ("profile","task","n","order","a","b"))
for seed in waiting.SEEDS:
    order = list(waiting.order(seed))
    balance(order, ("task","phase","mode","method"))
    assert all((a["order"], b["order"]) == (0,1) and a["method"] != b["method"]
               for a,b in zip(order[::2], order[1::2]))
""")
