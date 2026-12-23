"""Independent C caller for generated records."""

import subprocess as sp
import sys
from unittest import TestCase
from test_bootstrap_expr01 import LIB


class RecordABI(TestCase):
    def test_record_abi(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "emit_abi.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("layout entries", p.stdout)
        self.assertIn("refusals", p.stdout)
        self.assertIn("executables", p.stdout)
