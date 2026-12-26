"""Private field resolution for copies from struct parameters."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ValueFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "value_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("two owners 2", p.stdout)
        self.assertIn("limits", p.stdout)
