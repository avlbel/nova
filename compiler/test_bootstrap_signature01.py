"""B4 signature representations and their independent type consumer."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class Signatures(TestCase):
    def test_representation(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "signature_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("self ", p.stdout)
        self.assertIn("all ", p.stdout)
