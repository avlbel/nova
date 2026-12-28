"""Audit the old baseline, paired schedule and transfer criterion."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "carry"


class ManualCarry(unittest.TestCase):
    def run_script(self,*args):
        p = sp.run([sys.executable, "-BS", *args], cwd=HERE, capture_output=True,
                   text=True, timeout=30)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)

    def test_synthetic(self):
        self.run_script("check_direct.py")
        self.run_script("objects.py")

    def test_admission(self):
        self.run_script("-c", """
from admission import Result, evaluate, direct
r = Result((1.1,)*4,(1.,)*4,(1.2,)*4,32768,False)
assert r.challenger and r.qualifies
assert not Result(r.medians,r.low,r.high,32769,False).qualifies
assert not Result((1.11,)*4,r.low,r.high,32768,False).qualifies
assert not Result((1.09,1.10,1.10,1.10),r.low,r.high,32768,False).challenger
runs = direct.both(direct.HERE/"first",direct.HERE/"repeat")
results = evaluate(runs)
assert len(results)==38 and sum(len(g) for s in runs for g in s.pairs.values())==7296
assert all(len(value.medians)==4 for value in results.values())
""")
