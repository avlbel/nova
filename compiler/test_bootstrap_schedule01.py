"""Private B4 schedule works with complete checks and partial recovery."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class Schedule(TestCase):
    def test_driver(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "schedule_check.py", "--smoke"],
            capture_output=True,
            text=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("partial ok", p.stdout)
        self.assertIn("depth 32 True True", p.stdout)
