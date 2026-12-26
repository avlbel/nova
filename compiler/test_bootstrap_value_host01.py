"""Consume B4 value-parameter field links and exercise invalid table guards."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ValueHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "value_host.py", folder], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from value_fields import Reference, PAIR

for body, control, count in (
    ("let x=a\nvar y=b\nif y.n{return x.n}\nreturn 0", "pair", 2),
    ("ghost()\nlet p=a\nreturn p.n", "earlier", 1),
    ("let p=a\np.n=1\nreturn 0", None, 1),
    ("var p=a\np=A{n:9}\np.n=2\nreturn p.n", None, 2),
    ("var p=a\np=b\nreturn p.n", None, 1),
    ("let p:A=a\nreturn p.n", None, 0),
    ("let p=a\nlet q=p\nreturn q.n", None, 0),
    ("let p=other\nreturn p.n", None, 0),
    ("let p=third\nreturn p.n", None, 0),
):
    text = PAIR + "fn f(a:A,b:B,other:&A,third:&mut A)->i32{\n" + body + "\n}"
    pairs = sorted(Reference(text).fields.items())
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "E_TYPE", "ok", "ok", "ok", "ok"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 2, 0, 0, 0, 0])
