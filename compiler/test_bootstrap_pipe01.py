"""One-at-a-time checks must validate replies and also complete on large output."""

import subprocess as sp
import sys
from unittest import TestCase, skipUnless

from test_bootstrap_expr01 import LIB


@skipUnless(sys.platform.startswith("linux"), "the private client checks /proc")
class PipeChecks(TestCase):
    def test_round_trip(self):
        p = sp.run([sys.executable, "-S", LIB / "pipe_time.py", "--smoke"],
                   text=True, capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.splitlines(), [
            "verified fresh pipe 22",
            "rejected wrong-status wrong-out wrong-err",
            "verified large-reply",
        ])
