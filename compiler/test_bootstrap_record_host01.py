"""Consume B4 record and copied element targets under table corruption."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class RecordHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "emit_host.py", folder, "--extended-fields"], cwd=LIB, check=True, stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from record_fields import Reference, PAIR, TWO

for body, control, count in (
    ("", "pair", 2),
    ("ghost()\nlet p=A{n:2}\nreturn p.n", "earlier", 1),
    ("let x=a[0]\nlet y=x\ny.n=1\nreturn 0", None, 1),
    ("let x=a[0]\nvar y=x\ny.n=2\nreturn y.n", None, 2),
    ("let p=A{n:true}\nreturn p.n", None, 1),
    ("let p=A{n:1}\nlet q=p\nreturn q.n", None, 0),
    ("let x=a[0]\nlet y=x\nlet z=y\nreturn z.n", None, 0),
    ("var x=a[0]\nlet y=x\nreturn y.n", None, 0),
):
    text = PAIR + "fn f(a:&Array<A>)->i32{\n" + body + "\n}" if body else TWO
    pairs = sorted(Reference(text).fields.items())
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "E_TYPE", "ok", "ok", "ok"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 2, 0, 0, 0])
