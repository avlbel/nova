"""Open sign controls and offline verification of all three paired series."""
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

    def test_runtime_series(self):
        self.probe("open_time.py")

    def test_compilation_series(self):
        self.probe("open_cost.py")

    def test_common_inputs(self):
        self.probe("open_languages.py")
