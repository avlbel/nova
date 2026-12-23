"""Standalone emitter. Verify edges, own functions and generated programs."""

import subprocess as sp
import sys
from unittest import TestCase
from test_bootstrap_expr01 import LIB


class Emitter(TestCase):
    def test_emit(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "emit_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("own ", p.stdout)
        self.assertIn("conditions ok", p.stdout)
        self.assertIn("edges", p.stdout)
        self.assertIn("batch 1", p.stdout)
