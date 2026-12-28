"""No native compilers or archived timings required for the open sign controls."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "digitopen"


class OpenDigits(unittest.TestCase):
    def probe(self, script, *args):
        p = sp.run([sys.executable, "-BS", script, *args], cwd=HERE, capture_output=True,
                   text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_inputs(self):
        self.probe("check_inputs.py")

    def test_emission_and_limits(self):
        self.probe("check_open.py")

    def test_language_controls(self):
        self.probe("check_languages_open.py")

    def test_caller(self):
        self.probe("verify_open.py", "--caller-static")
