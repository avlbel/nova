"""B4 determines the order of signature, body and cycle checks on Nova."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class CallOrder(TestCase):
    def test_graph(self):
        self.check_script("order_check.py")

    def test_diagnostics(self):
        self.check_script("order_use.py")

    def check_script(self, name):
        run = sp.run(
            [sys.executable, "-S", LIB / name, "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
