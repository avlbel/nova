"""One text and one unrelated group are both called self in this study."""

import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ResultCost(TestCase):
    def test_scopes(self):
        for script, flags in (("indexed_time.py", ["--match"]), ("indexed_audit.py", [])):
            with self.subTest(script=script):
                report = sp.check_output(
                    [sys.executable, "-S", script, "--results", *flags, "result-cost"],
                    cwd=LIB, timeout=60, text=True)
                failures = report.split("\nexceeded ")[1].splitlines()[1:]
                self.assertIn("text/self", [line.split()[3] for line in failures])
                self.assertIn("group/self", [line.split()[3] for line in failures])
                self.assertEqual(report, (LIB / "result-cost/report.txt").read_text())
