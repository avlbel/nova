"""One ordinary launch, a repeated check, and a balanced schedule."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ProcessPhases(TestCase):
    def test_child(self):
        with tempfile.TemporaryDirectory() as work:
            p = sp.run([sys.executable, "-S", LIB / "process_phases.py", "--smoke", Path(work)],
                       text=True, capture_output=True, timeout=90)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("verified 12 calls", p.stdout)
            self.assertIn("rejected 6 faults", p.stdout)
            self.assertIn("balanced 12288", p.stdout)
