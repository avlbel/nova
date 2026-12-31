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

    def test_transition_and_push(self):
        sp.run([sys.executable, "-EBS", "-c", """
from transition import cases, unit, digest
from push import application
from exercise import ROOT
wide = ROOT / "wide"
first, *rows = (wide / "transition.txt").read_text().splitlines()
assert first == "unchanged 100 41 59"
runs = 0
for row, (label, values, small) in zip(rows, cases(), strict=True):
    size = 1 + sum(1 + v.count(".") for v in values)
    ok = small or all(v != "77" for v in values)
    expected = [label, digest(unit(values)[0]), size, 0 if small else 2,
                0 if ok else 2, 4 if ok else 2]
    assert row.split() == list(map(str, expected))
    runs += expected[-1]
assert len(rows) == 30 and runs == 114
it = iter((wide / "push.txt").read_text().splitlines())
for n in (128, 256):
    src = digest(application(n)[0])
    for path in ("A3", "candidate"):
        size, route, key, code, pos, count = next(it).split()
        assert (int(size),route,key,len(code),pos,int(count)) == (n,path,src,64,f"{n+5}:52",8)
assert not list(it)
"""], cwd=LAB, check=True, timeout=30)

    def test_missing_assembly(self):
        from shutil import copyfile
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as work:
            root = Path(work)
            for name in ("chain.sh", "wide.sh", "chain.awk", "wide.awk", "build.sh"):
                copyfile(LAB / name, root / name)
            for blank in (b"", b" \t\n"):
                for wrapper, part in (("wide", "wide.awk"), ("wide", "chain.awk"),
                                      ("chain", "chain.awk")):
                    (root / part).write_bytes(blank)
                    cmd = ["bash", root/(wrapper+".sh"), "gcc", root, root/"out"]
                    p = sp.run(cmd, capture_output=True, timeout=10)
                    self.assertEqual(p.returncode, 2)
                    self.assertFalse((root / "out").exists())
                    copyfile(LAB / part, root / part)
                for data, status in ((blank, 2), ((LAB / "wide.nova").read_bytes(), 0)):
                    (root / "wide.nova").write_bytes(data)
                    p = sp.run(["awk", "-v", "unit=generator", "-v",
                                "fragment="+str(root/"nested.nova"), "-f", LAB/"wide.awk"],
                               input=b"fn ordered_c(\n    if end - start > 256 { return false }\n",
                               capture_output=True, timeout=10)
                    self.assertEqual(p.returncode, status)
                    if status == 0:
                        self.assertIn(b"fn wide_loads(", p.stdout)
                        self.assertIn(b"return wide_loads(", p.stdout)
