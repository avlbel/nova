"""Recalculate the archived release comparison without external toolchains."""
from pathlib import Path
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent/"versus_c/blood/release26"


class Releases(unittest.TestCase):
    def test_paired_replay(self):
        p = sp.run([sys.executable,"-BS","compare26.py","--details"],
                   cwd=HERE,capture_output=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(p.stdout.count(b"2040 pairs 68 cells"),2)
        self.assertEqual(p.stdout.count(b"equal ELF False"),4)
        self.assertNotIn(b"ELF differs",p.stdout)
        self.assertIn(b"blood25 passed 8 / 8",p.stdout)
        self.assertIn(b"c passed 8 / 8",p.stdout)
        self.assertEqual((HERE/"first/products.json").read_bytes(),
                         (HERE/"repeat/products.json").read_bytes())
