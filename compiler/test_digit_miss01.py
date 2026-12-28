"""Small independent controls for counts, comparisons and gate arithmetic."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "digitlocal"


class DigitMiss(unittest.TestCase):
    def probe(self, script):
        p = sp.run([sys.executable, "-BS", script], cwd=HERE, capture_output=True,
                   text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_complement(self):
        self.probe("check_miss.py")

    def test_saved_miss(self):
        self.probe("miss_report.py")

    def test_scoring(self):
        self.probe("check_transfer.py")

    def test_saved_transfer(self):
        self.probe("transfer.py")
