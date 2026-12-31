"""Check the frozen A15 corpus and its relationship with A14."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/nested"


class NestedFields(unittest.TestCase):
    def invoke(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB, check=True,
                      capture_output=True, timeout=30).stdout

    def test_receipts(self):
        self.assertEqual(self.invoke("audit.py"), (LAB/"report.txt").read_bytes())

    def test_limits(self):
        self.invoke("-c", """
from audit import *
r = {x["name"]:x for x in map(json.loads,(ROOT/"audit.jsonl").read_text().splitlines())}
assert len(r) == 75
for name in ("one-child", "empty", "child-first", "child-last", "repeated"):
    for n in (127,128,129):
        row = r[f"{name}-{n}"]
        assert row["a3"] == "ok" and row["previous"]["reason"] == "signature"
        assert (row["error"] is None) == (n <= 128)
assert all(not r[f"flat-{n}"]["error"] for n in (128,129,256))
assert r["two-projections"]["error"]["reason"] == "body"
assert r["example"]["limit"] == [5770,5770]
assert r["exclusive-overlap"]["error"]["reason"] == "overlap"
for name in ("self", "self-after-flat", "mutual", "depth-two", "forward"):
    assert r[name]["error"]["reason"] == "signature"
""")

    def test_application(self):
        self.invoke("-c", """
from audit import *
def results(folder):
    for line in (folder / "checked.jsonl").read_text().splitlines():
        v = json.loads(line)
        v.pop("c11",None)
        if v["tool"] == "candidate": v["tool"] = "B4"
        yield v
assert list(results(ROOT)) == list(results(LAB/"example"))
with TemporaryDirectory() as work:
    src = Path(work)/"nested.nova"
    src.write_bytes(source(ROOT))
    run([sys.executable,"-EBS",LAB.parent/"nova01.py","--library","--check",src])
""")
