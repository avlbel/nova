"""The B4 extension supplies real member descriptors for immutable element copies."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LetHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "let_host.py", folder], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from let_fields import Reference
from param_fields import PAIR

for body, control, count in (
    ("let x=a[0]\nlet y=b[0]\nif y.n{return x.n}\nreturn 0", "pair", 2),
    ("ghost()\nlet x=a[0]\nreturn x.n", "earlier", 1),
    ("let x=a[0]\nx.n=1\nreturn 0", None, 1),
    ("let x=a[0]\na[0].n=42\nreturn x.n", None, 1),
    ("var x=a[0]\nreturn x.n", None, 0),
    ("let x:A=a[0]\nreturn x.n", None, 0),
):
    text = PAIR + "fn f(a:&mut Array<A>,b:&Array<B>)->i32{\n" + body + "\n}"
    pairs = sorted(Reference(text).fields.items())
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "ok", "ok"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 1, 0, 0])
