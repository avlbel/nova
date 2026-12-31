"""A13 admission and behaviour checked independently of participant code."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/intent"


class AdviceIntent(unittest.TestCase):
    def invoke(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB, check=True,
                      capture_output=True, timeout=20).stdout

    def test_receipts(self):
        for script, file in [("evaluate.py", "report.txt"), ("deviation.py", "sensitivity.txt")]:
            self.assertEqual(self.invoke(script), (LAB / file).read_bytes())

    def test_counterexample(self):
        self.invoke("-c", """
from oracle import *
assert all(apply(source(), EDIT[k]) == goal(k) for k in "DT")
assert goal("D") != goal("T")
assert answer("D", b"") == b"A\\n" and answer("T", b"") == b"\\nA"
assert answer("D", b"1\\n") == answer("T", b"1\\n")
assert sum(answer("D", d) != answer("T", d) for d in hidden()) == 354
""")

    def test_assignment(self):
        self.invoke("-c", """
from evaluate import *
from deviation import extra
rows = list(joined())
assert len(rows) == 24 and all(x["first_ok"] and x["final_ok"] for x in rows)
assert all(x["target"] == x["task"] for x in rows)
assert Counter((x["task"],x["mode"]) for x in rows) == {
    (t,m):6 for t in "DT" for m in ARMS}
assert extra() == ("14",610,7) and seats()["14"] == ("D",6,"body")
assert price([dict(x,final_ok=False) for x in rows]) == (14066,0,None)
""")
