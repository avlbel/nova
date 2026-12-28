"""Small protocol controls. No timing data or external compilers required."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "digitlocal"


class DigitBounds(unittest.TestCase):
    def control(self, script):
        p = sp.run([sys.executable, "-BS", script], cwd=HERE, capture_output=True,
                   text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_schedule_and_inputs(self):
        self.control("check_grid.py")

    def test_archive(self):
        self.control("check_archives.py")

    def test_scoring(self):
        self.control("check_replay.py")
