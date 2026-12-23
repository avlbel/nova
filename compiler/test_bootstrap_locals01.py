"""B4 locals. Compare both front ends and both IR modes on errors and limits."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LocalTypes(TestCase):
    def test_local_types(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "local_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("all ", p.stdout)
        self.assertIn("priority ok", p.stdout)
        self.assertIn("depth ok", p.stdout)
