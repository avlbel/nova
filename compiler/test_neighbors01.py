"""Static controls and reproduction of the two E/R series without an external toolchain."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

DIR = Path(__file__).resolve().parent / "versus_c" / "neighbors"


class Neighbors(unittest.TestCase):
    def run_script(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=DIR, capture_output=True,
                   text=True, timeout=60)
        self.assertEqual(p.returncode, 0, (args, p.stderr, p.stdout[-1000:]))
        return p.stdout

    def test_analysis(self):
        self.run_script("check_lower.py")
        self.assertIn("rejected 58 programs in 4 modes", self.run_script("faults.py", "--static"))
        self.assertIn("reload", self.run_script("transfer.py", "--static"))

    def test_controls(self):
        self.run_script("check_timing.py")
        self.run_script("check_price.py")
        self.run_script("check_summary.py")
        self.run_script("-c", "import machine; machine.check()")

    def test_execution(self):
        self.assertIn("gcc reload 1.10", self.run_script("summary.py"))
        self.assertIn("matched 36 applications", self.run_script("machine.py"))

    def test_build(self):
        self.run_script("compile_price.py", "--check-timing")
