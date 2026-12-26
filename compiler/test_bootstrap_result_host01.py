"""Use and corrupt the new result links in a real, temporary installation."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ResultHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "result_host.py", folder], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", r"""
import json
from result_fields import Reference, FACTORIES

for body, control, count in (
    ("let x=make()\nvar y=flag()\nif y.n{return x.n}\nreturn 0", "pair", 2),
    ("ghost()\nlet p=make()\nreturn p.n", "earlier", 1),
    ("let p=make()\np.n=1\nreturn 0", None, 1),
    ("var p=make()\np=echo(make())\np.n=2\nreturn p.n", None, 2),
    ("var p=make()\np=flag()\nreturn p.n", None, 1),
    ("let p:A=make()\nreturn p.n", None, 0),
    ("let p=make()\nlet q=p\nreturn q.n", None, 0),
):
    text = FACTORIES + "fn f()->i32{\n" + body + "\n}"
    pairs = sorted(Reference(text).fields.items())
    assert len(pairs) == count
    print(json.dumps([text, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok", "E_UNKNOWN", "E_MUT", "ok", "E_TYPE", "ok", "ok"])
            self.assertEqual([len(used) for result, used in rows if result[0] == "ok"], [2, 2, 0, 0])
