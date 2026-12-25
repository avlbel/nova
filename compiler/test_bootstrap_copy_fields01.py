"""An immutable local copy may carry the source snapshot's field identity."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class CopiedFields(TestCase):
    def test_fields(self):
        p = sp.run([sys.executable, "-S", LIB / "copy_fields.py", "--smoke"],
                   text=True, capture_output=True, timeout=180)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("copies 0/44 -> 44/44", p.stdout)
        self.assertIn("limits", p.stdout)
