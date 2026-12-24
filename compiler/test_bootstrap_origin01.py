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
        # 1357 cases include 28 structural exclusions and 3 out-of-range literals.
        # Only the remaining 1326 are repeated with one missing slot.
        self.assertIn("requests 2683 {0: 31,", run.stdout)
        self.assertIn("9: 1326}", run.stdout)
