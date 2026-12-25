"""Direct parameter field links must work in the absence of conditional bindings."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ParameterFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "param_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("ordered 0/47 -> 47/47", p.stdout)
        self.assertIn("limits", p.stdout)
