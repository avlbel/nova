"""Private B4 links for locals initialized from direct calls."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ResultFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "result_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("ordered let 52 var 66", p.stdout)
        self.assertIn("limits", p.stdout)
