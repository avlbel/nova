"""Recompute the D134 observations without compilers, affinity or tiktoken."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

TRIAL = Path(__file__).resolve().parent / "trials" / "radix"


class RadixRepair(unittest.TestCase):
    def run_trial(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=TRIAL, text=True,
                   capture_output=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_examples_and_forms(self):
        self.run_trial("controls.py")
        self.run_trial("check_score.py")

    def test_schedule(self):
        self.run_trial("check_native.py")

    def test_replay(self):
        self.run_trial("-c", """
from cases import ROOT
import cost
import native
import score

sessions = score.evaluate()
prices = native.read(score.SCORES)
assert len(sessions) == len(prices) >= 24
for (result,log),row in zip(sessions,prices,strict=True):
    assert all(str(v)==row[k] for k,v in result.items())
    assert len(log)==int(row["commands"])
    assert int(row["total"])==int(row["received"])+int(row["sent"])
    assert int(row["charged"])==int(row["total"])+int(row["preparation"])
    assert int(row["total"])==sum(int(row[op+"_tokens"])
        for op in ("card","read","find","first","final","denied"))
native.replay(ROOT/"pilot",native.PILOT)
runtime = native.results()
for r,_ in sessions:
    for mode in native.NOVA:
        for bound in cost.LIMITS:
            assert cost.accepted(r,mode,bound,runtime) in (True,False)
""")
