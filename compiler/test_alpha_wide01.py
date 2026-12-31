"""Audit constructor limits and compare the old and experimental manifests."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/nested"


class WideConstructors(unittest.TestCase):
    def test_receipts(self):
        sp.run([sys.executable, "-EBS", "-c", """
from constructors import *
from exercise import ROOT
records = (ROOT / "wide/report.txt").read_text().splitlines()
assert records[0] == "unchanged 100"
it = iter(records[1:])
count = fresh = 0
for label, raw, main, new in accepted():
    fresh += int(new)
    for kit in ("A3","candidate"):
        name, tag, src, code, size, stack, capacity = next(it).split()
        assert name == label and tag == kit and src == digest(raw) and len(code) == 64
        assert int(size)>0 and int(capacity)>0 and int(stack)>=0
        count += 1
assert count == 16 and fresh == 6
for label, raw in refusals():
    assert next(it).split() == [label,"refused",digest(raw)]
assert not list(it) and len(records)==29
"""], cwd=LAB, check=True, timeout=30)

    def test_checker(self):
        for cc in ("gcc", "clang"):
            def manifest(name):
                return {row.split()[1]:row.split()[0]
                        for row in (LAB / name / (cc+".txt")).read_text().splitlines()[5:]}
            old, new = manifest("chain"), manifest("wide")
            self.assertEqual(set(old), set(new))
            self.assertEqual({k for k in old if old[k]!=new[k]}, {"emit","generator.nova"})
