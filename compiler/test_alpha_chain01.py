"""Receipt tests for two direct reads on A15 nested values."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/nested"


class FieldChain(unittest.TestCase):
    def invoke(self, script):
        sp.run([sys.executable, "-EBS", "-c", script], cwd=LAB, check=True,
               capture_output=True, timeout=30)

    def test_selected(self):
        self.invoke("""
from projections import *
from app import direct
assert direct() == (ROOT/"chain/compare.nova").read_bytes()
run([sys.executable,"-EBS",LAB.parent/"nova01.py","--library","--check",ROOT/"chain/compare.nova"])
rows = [json.loads(v) for v in (ROOT/"chain/fields.jsonl").read_text().splitlines()]
old = rows.pop(0)["old"]
assert len(old) == 75 and sum(a for _,_,a in old) == 33
assert [label for label,b,_ in old if b] == ["chained-read","two-projections"]
assert sum(bool(r["code"]) for r in rows) == 8
for (label, body, expected, field), r in zip(extra(), rows, strict=True):
    src = (PREFIX + body + "\\n").encode()
    assert r["name"] == label and r["src"] == digest(src)
    assert ("ok" if not r["error"] else r["error"]["reason"]) == expected
    assert (not r["error"]) == bool(r["code"])
    if field:
        assert src[slice(*r["detail"])] == field.encode()
        assert r["error"]["reason"] == "unknown_field"
d = {r["name"]:r for r in rows}
assert d["(p.bad).also_bad"]["error"]["pos"] == "5:34"
assert d["(p.a).bad"]["error"]["pos"] == "5:33"
""")

    def test_application(self):
        self.invoke("""
from projections import *
from field_copy import module
def facts(folder):
    for line in (folder / "checked.jsonl").read_text().splitlines():
        r = json.loads(line)
        r.pop("c11",None)
        yield r
assert list(facts(ROOT/"chain")) == list(facts(ROOT))
data = (ROOT/"chain/snapshot.txt").read_text().splitlines()
assert len(data)==27 and sum(int(v.split()[-1]) for v in data if len(v.split())==5)==72
for field,line in zip(["n","len","byte_len"],data[::9],strict=True):
    name, src, code, reason, b4, pos = line.split()
    assert name == field and digest(module(name).encode()) == src
    assert reason == "E_BORROW" and b4 == "overlap"
""")

    def test_constructor_limits(self):
        rows = (LAB / "chain/width.txt").read_text().splitlines()[1:]
        self.assertEqual(len(rows), 24)
        for row in rows:
            depth, n, nodes, kit, check, emit, size = row.split()
            self.assertEqual((int(depth)+1)*int(n)+1, int(nodes))
            self.assertEqual(int(check), 0)
            self.assertEqual(int(emit), 2 if int(nodes)>256 else 0)
            self.assertEqual(int(size)>0, int(emit)==0)
