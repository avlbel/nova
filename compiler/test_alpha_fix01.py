"""A11 transcript checks with no toolchain, timing run or tokenizer needed."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/fix"


class RepairTrial(unittest.TestCase):
    def test_program_cost(self):
        for args, file in [([], "report.txt"), (["--csv"], "medians.csv")]:
            self.assertEqual(self.invoke("runtime.py", "results", *args), (LAB / file).read_bytes())

    def invoke(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB, check=True,
                      capture_output=True, timeout=20).stdout

    def test_receipts(self):
        self.assertEqual(self.invoke("prices.py"), (LAB / "prices.txt").read_bytes())

    def test_edits(self):
        self.invoke("-c", """
from prices import *
from task import apply
assert apply(b"abcdef",'[[3,0,6],"*"]') == b"*abc*def*"
assert apply(b"aa",'["a","b"]') == b"bb"
for bad in ('[[-1],"*"]', '[[2,2],"x"]', '[[true],"x"]', '[]', '[""," "]', 'null'):
    assert apply(b"aa", bad) is None
assert apply("α".encode(), '[[1],"x"]') is None
for name in "NW":
    assert not minimal(name, source(name)) and not minimal(name, goal(name)+b" ")
rows = list(joined())
assert len(rows) == 36 and all(r["first_ok"] and r["final_ok"] for r in rows)
assert len({r["final"] for r in rows}) == 2
assert price(rows, lambda r: False) == (19937, 0, None)
""")
