"""An installed B4 parser supplies element field declarations without test injection."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class IndexedHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "indexed_host.py", folder], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", """
import json, indexed_fields as f
texts = list(f.directed())
for index, control in [(0, "pair"), (11, "earlier"), (12, None), (13, None)]:
    source = texts[index]
    pairs = sorted(f.Reference(source).fields.items())
    print(json.dumps([source, [], pairs, control]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([(result[0], len(used)) for result, used in rows],
                             [("ok", 2), ("E_UNKNOWN", 0), ("ok", 0), ("ok", 0)])
