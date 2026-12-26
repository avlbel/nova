"""A local array and mutable element link must reach the consumer."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ArrayHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "array_host.py", folder], cwd=LIB, check=True, stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from array_fields import Reference, PAIR, TWO

for body, control, count in (
    ("", "pair", 2),
    ("ghost()\nreturn a[0].n", "earlier", 1),
    ("let x=a[0]\nx.n=1\nreturn 0", None, 1),
    ("var x=a[0]\nx.n=2\nreturn x.n", None, 2),
    ("let y=a\nreturn a[0].n", None, 1),
    ("var x=arg[0]\nreturn x.n", None, 1),
    ("var x:A=a[0]\nreturn x.n", None, 0),
    ("let other=a\nreturn other[0].n", None, 0),
):
    text = PAIR + "fn f(arg:&Array<A>)->i32{var a=Array<A>()\n" + body + "\n}" if body else TWO
    pairs = sorted(Reference(text).fields.items())
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "E_MOVE", "ok", "ok", "ok"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 2, 1, 0, 0])
