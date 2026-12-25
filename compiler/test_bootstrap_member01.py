"""The isolated B4 checker consumes verified entity field identities."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class Members(TestCase):
    def test_consumed(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "host"
            cmd = [sys.executable, "-S"]
            sp.run([*cmd, "emit_host.py", folder, "--members"], cwd=LIB, check=True,
                   stdout=sp.PIPE, timeout=180)
            data = sp.check_output(
                [*cmd, "-c", "import json, member_cases; print(json.dumps(member_cases.controls()))"],
                cwd=LIB, timeout=30
            )
            self.assertEqual(len(json.loads(data)), 5)
            p = sp.run([*cmd, "-c", (LIB / "member_child.py").read_text()],
                       cwd=folder, input=data, capture_output=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(b"controls 9 23", p.stdout)
            self.assertIn(b"E_MOVE", p.stdout)
            self.assertIn(b"E_UNKNOWN", p.stdout)
