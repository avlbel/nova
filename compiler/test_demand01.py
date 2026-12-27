"""Read the P3 archives without invoking native programs or requiring tiktoken."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "trials/demand"


class DemandRegression(unittest.TestCase):
    def run_script(self, name):
        p = sp.run([sys.executable, "-BS", name], cwd=HERE, capture_output=True,
                   text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_interruption(self):
        self.run_script("check_recovery.py")

    def test_native_archives(self):
        rows = [line.split() for line in self.run_script("native.py").splitlines()]
        self.assertIn(["replacement", "b4", "1.1", "0", "15019", "12", "6",
                       "2503.17", "1553.17", "1632.33"], rows)
        self.assertIn(["replacement", "b4", "1.1", "1", "15634", "12", "6",
                       "2605.67", "1655.67", "1734.83"], rows)
        self.assertEqual(sum(r[0] == "all" for r in rows), 8)
