"""Small executable controls for the private Wallet and Queue retry trial."""
from pathlib import Path
import shutil
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent / "trials/retry"


class Trial(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=HERE, text=True,
                   capture_output=True, timeout=45)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_budget_and_replayed_verdict(self):
        self.invoke("from preflight import errors; errors()")

    @unittest.skipUnless(shutil.which("diff") and shutil.which("patch"), "requires GNU diff/patch")
    def test_stale_replacement_and_delivery(self):
        self.invoke("""
from preflight import FORMS, schedule, control
for form in FORMS:
    control(next(k for k, v in schedule().items() if v[2] == form))
""")

    def test_adapter_and_vectors(self):
        self.invoke("""
from cards import digest, HERE
from forge import adapter
from truth import FIELDS
from vectors import make, oracle
import json
manifest = json.loads((HERE / "vectors.json").read_text())
for field in FIELDS:
    assert "s.f_"+field+";" in adapter("W", True)
for t in "WQ":
    rows, data = make(t, "probe")
    assert manifest[t+"-probe.in"] == [len(data), digest(data)]
    reply = oracle(t, 3, rows)
    assert manifest[t+"-probe-3.out"] == [len(reply), digest(reply)]
""")

    def test_denominators_and_separate_bases(self):
        self.invoke("""
from wq_price import certify, joins, passes, LIMIT
assert not passes((100, 0), (10, 4))
assert not passes((100, 2), (10, 0))
assert not passes((100, 2), (10, 1))
assert passes((100, 2), (95, 2)) and not passes((100, 2), (96, 2))
assert passes((100, 2), (190, 4))
actions = [dict(seat="p", task="W", block=0)]
details = [dict(seat="p", task="W", initial=0, correct=1, sha="1234")]
base = dict(task="W", block=0, name="n1234", peak=LIMIT, worst=1.1, orders=1.11)
gates = [dict(base, base="inplace"), dict(base, base="value", worst=1.15, orders=1.17)]
r, = joins(actions, details, gates)
assert r["correct"] and not r["both_correct"]
assert r["first_worst_110"] and not r["both_worst_110"] and r["both_worst_125"]
assert not r["first_orders_110"] and r["first_orders_125"]
gates[0]["peak"] += 1
r, = joins(actions, details, gates)
assert not r["first_worst_150"]
assert not any(any(r.values()) for r in certify([], {"builds":True}).values())
""")

    def test_order_and_median_of_paired_ratios(self):
        self.invoke("""
from collections import Counter
from wq_measure import schedule, SEEDS
from scoring import summarize
rows = list(schedule([("Q", 2, "n123")], SEEDS[0]))
assert len(rows) == 120
assert set(Counter((r[4],r[5],r[7]) for r in rows).values()) == {15}
items = [(100, 100, 200, 200, 1, 2, "AB"), (1, 2, 200, 200, 1, 2, "BA")] * 15
s = summarize(items)
assert s["ratio"] == 1.5 and s["ab"] == 1 and s["ba"] == 2 and s["peak"] == 2
assert summarize(items*2)["ratio"] == s["ratio"]
""")
