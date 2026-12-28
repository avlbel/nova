"""Reproduce the two-assignment histories without external compilers or a tokenizer."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

FOLDER = Path(__file__).resolve().parent / "trials" / "bundle"


class BundleRepair(unittest.TestCase):
    def replay(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=FOLDER, text=True,
                   capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_budget_and_edits(self):
        self.replay("controls.py")
        self.replay("check_cost.py")

    def test_pairing_and_noise(self):
        self.replay("check_native.py")

    def test_archive(self):
        self.replay("rereads.py")
        self.replay("-c", """
import json
from cases import ROOT
from score import evaluate
from native import results
from versus_c.calls.measure import read

facts, programs, sessions = evaluate()
assert programs == json.loads((ROOT / "programs.json").read_text())
prices = read(ROOT / "scores.csv")
assert len(sessions) == len(prices) == 24
for (grade, log), row in zip(sessions, prices, strict=True):
    assert all(str(value) == row[key] for key, value in grade.items())
    assert len(log) == int(row["commands"])
    assert int(row["total"]) == int(row["sent"]) + int(row["received"])
    assert int(row["charged"]) == int(row["total"]) + int(row["preparation"])
stats = results()
assert all(("b4", task, i) in stats and ("nova", task, i) in stats
           for task, versions in programs.items() for i in range(len(versions)))
""")
