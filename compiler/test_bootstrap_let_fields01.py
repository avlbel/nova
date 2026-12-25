"""Field targets from immutable indexed initializers."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LetFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "let_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("ordered 0/123 -> 123/123", p.stdout)
        self.assertIn("limits", p.stdout)
