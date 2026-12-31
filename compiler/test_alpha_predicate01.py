"""Preserve non-applicability, early error locations and paired A7 controls."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


LAB = Path(__file__).resolve().parent / "alpha/count"


class ConditionalIncrement(unittest.TestCase):
    def command(self, *args):
        return sp.run([sys.executable, "-EBS", *args], cwd=LAB,
                      capture_output=True, timeout=30, check=True).stdout

    def test_controls(self):
        self.assertEqual(self.command("controls.py"), b"4 18 11 ok\n")

    def test_frozen_trials(self):
        for args, file in [([], "report.txt"), (["--csv"], "medians.csv")]:
            output = self.command("summarize.py", "results", *args)
            self.assertEqual(output, (LAB / file).read_bytes())

    def test_emit(self):
        plain = self.command("candidate.py", "plain", "../wc.nova")
        both = self.command("candidate.py", "both", "../wc.nova")
        self.assertNotEqual(both, plain)
        for text in (both, plain):
            for site in (b"18:32", b"20:44", b"24:15"):
                self.assertEqual(text.count(b'"overflow","' + site + b'"'), 1)
        self.assertIn(b"v_s.f_words+=((size_t)", both)
