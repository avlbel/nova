"""One value copy carries a field owner, never the source's write permission."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class DirectHost(TestCase):
    def test_consumed(self):
        cmd = [sys.executable, "-S"]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            sp.run([*cmd, "emit_host.py", folder, "--direct-copies"], cwd=LIB, check=True, stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from direct_fields import Reference, HEAD, TWO

for body, control, count in (
    ("", "pair", 2),
    ("ghost()\nlet p=make()\nlet q=p\nreturn q.n", "earlier", 1),
    ("let x=make()\nlet y=x\ny.n=1\nreturn 0", None, 1),
    ("let x=A{n:2}\nvar y=x\ny.n=3\nreturn y.n", None, 2),
    ("let x=make()\nvar y=x\ny=B{n:false}\nreturn y.n", None, 1),
    ("let x=make()\nlet y=x\nlet z=y\nreturn z.n", None, 0),
    ("var x=make()\nlet y=x\nreturn y.n", None, 0),
    ("let x:A=make()\nlet y=x\nreturn y.n", None, 0),
    ("let x=A{n:2}\nvar y:A=x\nreturn y.n", None, 0),
    ("let x=make()\nlet y=x\nreturn y.unknown", None, 0),
):
    text = HEAD + "fn f()->i32{\n" + body + "\n}" if body else TWO
    ref = Reference(text)
    pairs = sorted((i, t) for i, t in ref.fields.items() if t)
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "E_TYPE", "ok", "ok", "ok", "ok", "E_TYPE"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 2, 0, 0, 0, 0])

    def test_strict_controls(self):
        p = sp.run([sys.executable, "-S", LIB / "direct_strict.py", "--smoke"],
                   text=True, capture_output=True, timeout=240)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("remove direct ok 1 0 0 1 1", p.stdout)
        self.assertIn("both direct ok 2 2 0 1 0 -", p.stdout)
        self.assertIn("earlier ir E_UNKNOWN 0 0 0 0 0 -", p.stdout)
