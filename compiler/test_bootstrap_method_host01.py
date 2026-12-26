"""Consume B4 field facts without discarding borrow or snapshot checks."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class MethodHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "method_host.py", folder], cwd=LIB, check=True, stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from method_fields import Reference, PAIR, TWO, ARGS

for body, control, count in (
    ("", "pair", 2),
    ("ghost()\nlet p=a.get(k)\nreturn p.n", "earlier", 1),
    ("let x=a.get(k)\nx.n=1\nreturn 0", None, 1),
    ("let x=a.get_mut(k)\nx.n=2\nreturn x.n", None, 2),
    ("let x=b.read(h)\nx.n=false\nreturn 1", None, 1),
    ("let x=b.read(h)\nif x.n{return 0}\nreturn 1", None, 1),
    ("let x:&A=a.get(k)\nreturn x.n", None, 0),
    ("let y=a.get(k)\nlet x=y\nreturn x.n", None, 0),
):
    text = PAIR + "fn f(" + ARGS + ")->i32{\n" + body + "\n}" if body else TWO
    pairs = sorted(Reference(text).fields.items())
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "E_MUT", "ok", "ok", "ok"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 2, 1, 0, 0])
