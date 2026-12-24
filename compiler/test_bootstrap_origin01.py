"""First-error predictions are checked independently of B4 admission."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ReferenceDiagnostics(TestCase):
    def test_precedence(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "precedence_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("mutability first would change 256 of 1152", run.stdout)
        self.assertIn("requests 2684", run.stdout)
