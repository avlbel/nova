"""B4 scalar inference. The smoke run includes the library and priority cases."""

import subprocess as sp
import sys
from unittest import TestCase
from test_bootstrap_expr01 import LIB


class ScalarTypes(TestCase):
    def test_scalars(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "scalar_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("verified functions", p.stdout)
        self.assertIn("priority ok", p.stdout)
        self.assertIn("expression depth ok", p.stdout)
