"""Member resolution of an indexed receiver is separate from index validity."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class IndexedFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "indexed_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("ordered 0/56 -> 56/56", p.stdout)
        self.assertIn("limits", p.stdout)
