"""Replay the second agent trial without launching a model or compiler."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/fix"


class OpenFunction(unittest.TestCase):
    def invoke(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB, check=True,
                      capture_output=True, timeout=20).stdout

    def test_bill(self):
        self.assertEqual(self.invoke("visible_price.py"), (LAB / "visible/report.txt").read_bytes())

    def test_actions(self):
        self.invoke("-c", """
from visible_price import *
from task import seats as old
data = list(joined())
assert len(data) == 24 and seats() == {s:r for s,r in old().items() if r[2] != "move"}
assert all(r["first_ok"] and r["final_ok"] and r["edits"] == 1 for r in data)
assert sum(r["commands"] for r in data) == 57
assert all(r["bodies"] == 0 and r["offsets"] == (r["mode"] == "hint") for r in data)
for mode, reads in [("hint", 0), ("body", 9)]:
    group = [r for r in data if r["mode"] == mode]
    assert sum(x["initial"] for x in group) == 660
    assert sum(x["all_reads"] for x in group) == reads
assert price(data, lambda r: False) == (13752, 0, None)
""")
