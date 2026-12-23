"""First B4 expression decisions compared with whole-module diagnostics."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class Projection(TestCase):
    def test_return_types(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "projection_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("self ", p.stdout)
        self.assertIn("all ", p.stdout)
