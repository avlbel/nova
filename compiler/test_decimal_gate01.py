"""Reproduce the numeric gate prototype without a native toolchain."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "decimal"


class NumericGate(unittest.TestCase):
    def run_script(self,*args):
        p = sp.run([sys.executable, "-BS", *args], cwd=HERE, capture_output=True,
                   text=True, timeout=45)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)

    def test_cost_controls(self):
        self.run_script("check_price.py")

    def test_native_controls(self):
        self.run_script("check_runtime.py")

    def test_archives(self):
        self.run_script("price.py")

    def test_checked_ir(self):
        self.run_script("-c","import verify_gate; verify_gate.directed('value')")
