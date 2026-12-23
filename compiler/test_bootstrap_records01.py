"""Records. Whole library subset and diagnostic priority."""

import subprocess as sp
import sys
from unittest import TestCase
from test_bootstrap_expr01 import LIB


class RecordValues(TestCase):
    def test_record_constructors(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "record_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("enter_expr", p.stdout)
        self.assertIn("priority", p.stdout)
        self.assertIn("extracted", p.stdout)
