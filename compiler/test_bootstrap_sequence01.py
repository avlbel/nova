"""One process must not retain an earlier document or invocation options."""

import subprocess as sp
import sys
from unittest import TestCase, skipUnless

from test_bootstrap_expr01 import LIB


@skipUnless(sys.platform.startswith("linux"), "the sequence probe reads /proc")
class CheckSequence(TestCase):
    def test_change_input_and_mode(self):
        p = sp.run([sys.executable, "-S", LIB / "let_sequence.py", "--smoke"],
                   text=True, capture_output=True, timeout=90)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([row.split()[:3] for row in p.stdout.splitlines()],
                         [["python", "alternate", "36"], ["python", "shuffle", "36"]])
