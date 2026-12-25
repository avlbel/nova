"""Direct parameter field targets are produced by the installed B4 extension."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ParameterHost(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "param_host.py", folder], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=180)
            data = sp.check_output([*cmd, "-c", """
import json, param_preview as test
for i, (_, s) in enumerate(test.cases()):
    print(json.dumps([s, *test.prepare(s), {0:'pair', 5:'earlier'}.get(i)]))
"""], cwd=LIB, timeout=30)
            p = sp.run([*cmd, "-c", (LIB / "param_preview_child.py").read_text(), "native"],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = [json.loads(row) for row in p.stdout.splitlines()]
            self.assertEqual([result[0] for result, _ in rows],
                             ["ok"] * 4 + ["E_MUT", "E_UNKNOWN", "E_TYPE", "E_TYPE", "ok", "ok"])
            self.assertEqual([len(sites) for result, sites in rows if result[0] == "ok"],
                             [2, 1, 1, 3, 0, 0])
