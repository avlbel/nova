"""The isolated B4 pass must preserve links and distinguish equal field names."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class SnapshotFields(TestCase):
    def test_links(self):
        p = sp.run([sys.executable, "-S", LIB / "snapshot_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("before 0/44 after 44/44", p.stdout)
        self.assertIn("six {'accepted_fields': 44, 'accepted_with_fields': 6,", p.stdout)
        self.assertIn("limits", p.stdout)
