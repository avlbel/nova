"""Reissue the full B4 generator through a field-aware installation."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ProfileSeed(TestCase):
    def test_seed(self):
        p = sp.run([sys.executable, "-S", LIB / "profile_seed.py", "--smoke"],
                   text=True, capture_output=True, timeout=240)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("gcc generator", p.stdout)
        self.assertIn("gcc refused E_UNKNOWN", p.stdout)
        self.assertIn("gcc verified initial C", p.stdout)
