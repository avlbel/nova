"""Audit A8 terminal records and the exact submitted compilation units offline."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/library"


class DecimalTrial(unittest.TestCase):
    def command(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB,
                      capture_output=True, timeout=30, check=True).stdout

    def test_recorded_scores(self):
        self.assertEqual(self.command("prices.py"), (LAB / "prices.txt").read_bytes())

    def test_receipts(self):
        for args, file in [([], "report.txt"), (["--csv"], "medians.csv")]:
            output = self.command("runtime.py", "results", *args)
            self.assertEqual(output, (LAB / file).read_bytes())

    def test_decimal(self):
        # The client remains an ordinary Nova module. Capture source positions
        # and distinguish full modules even when client bytes coincide.
        self.command("-c", """
from play import *
from rewrite import LIB, solutions
from ledger import verified
from prices import calls
assert len(list(verified())) == 24
assert all(calls(rows[-1]) == ({"N": 1, "W": 3}[seats()[seat][0]]
           if seats()[seat][2] == "library" else 0) for seat, rows in verified())
assert len(set(small for row, src, small in solutions())) == 4
for row, src, small in solutions():
    assert unit(small, True) == small + b"\\n" + LIB and unit(small, False) == small
    assert digest(unit(small, True)) != digest(unit(small, False))
""")
