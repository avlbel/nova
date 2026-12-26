"""Private field resolution for record literals and copied elements."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class RecordFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "record_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("two owners 2", p.stdout)
        self.assertIn("limits", p.stdout)
