"""Assignment order in the general B4 and in the isolated diagnostic study."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class AssignmentOrder(TestCase):
    def run_script(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=LIB, capture_output=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_existing_decisions_and_execution(self):
        report = self.run_script("dual_order.py")
        self.assertIn(b"432 independent predictions, 60 runtime outcomes", report)
        self.assertIn(b"archive checked without executing B4", report)

    def test_staged_compiler_only(self):
        self.run_script("-c", r"""
from tempfile import TemporaryDirectory
from dual_stage import HERE, Path, stage, SITE, POSITION

before = {p.name:p.read_bytes() for p in HERE.glob("*.nova")}
with TemporaryDirectory() as work:
    private = Path(work)/"private"
    path = stage(private)
    try:
        stage(private)
    except FileExistsError:
        pass
    else:
        raise AssertionError("replaced existing destination")
    diff = {p.name for p in path.glob("*.nova") if before[p.name]!=p.read_bytes()}
    assert diff == {"owner.nova","owner_emit.nova"}
    assert (path/"owner_emit.nova").read_bytes() == (HERE/"pair-stage/before.txt").read_bytes()
    assert (path/"locals.nova").read_bytes() == before["locals.nova"]
    assert ' owner-locals.input > "$work/locals.nova"' in (path/"owner_sources.sh").read_text()
    owner, body = [(path/name).read_text() for name in ("owner.nova","owner-locals.input")]
    assert "fn dual_site(" in owner and "fn receiver_order(" in owner
    assert "fn receiver_live(" not in owner
    assert body.count(SITE)==1 and body.count(POSITION)==0
    assert body.index("lhs.kind == 15 && mode == 13 && extended") < body.index(SITE)
    assert body.count("receiver_order(&targets)") == 1
    assert "if ordered { row.at = row.detail - 1 }" in body
assert before == {p.name:p.read_bytes() for p in HERE.glob("*.nova")}
""")

    def test_coordinates_are_checked(self):
        self.run_script("-c", r"""
import json
from dual_check import dumps, message, python_error, validate_move
from dual_cases import B, F, M

text = "// ёж\r\n" + M + F + B + "\n}\n"
raw = text.encode()
a = message(text, text.index("&mut x,0"))
b = message(text, text.index("x.len"))
target = python_error(raw)
validate_move(raw,a,b,target)
span = json.loads(b)["span"]
assert text.index("x.len") != span[0]
for new in (a, b"0\n", b.replace(b"overlap", b"size"),
            (dumps({**json.loads(b),"span":[span[0],span[1]+1]})+"\n").encode()):
    try:
        validate_move(raw,a,new,target)
    except AssertionError:
        continue
    raise AssertionError(new)
""")

    def test_pair_schedule(self):
        self.run_script("-c", r"""
from collections import Counter
import dual_cost as c
assert tuple(c.SEEDS.values()) == (29101,29102)
for seed in c.SEEDS.values():
    rows = list(c.schedule(seed))
    assert len(rows) == 64512 and len(set(rows)) == 64512
    pairing = Counter(row[1:] for row in rows)
    for (cmd,name),tag,kind,order in c.product(c.CASES,c.TAGS,("candidate","control"),("AB","BA")):
        n = 64 if name in (*c.prior.LARGE,"large","tail") else 256
        assert pairing[cmd,name,tag,kind,order] == n
""")

    def test_paired_archive(self):
        report = self.run_script("dual_check.py")
        self.assertIn(b'"distinct": 805', report)
        self.assertIn(b'"accepted": 72', report)
        self.assertIn(b'"cross": 60', report)
        self.run_script("-c", r"""
from dual_cost import extra, SINGLE
items = extra()
assert set(items) == set(SINGLE)
for name,(raw, before, after) in items.items():
    assert (name == "tail") == (len(raw)>1024)
    assert (before==after) == (name in ("write","later"))
    assert (before==b"0\n") == (name=="write")
""")
