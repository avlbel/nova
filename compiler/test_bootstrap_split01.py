"""Private B4 phase control must agree with the installed admission criteria."""
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
from unittest import TestCase, skipUnless

from test_bootstrap_expr01 import LIB


class PhaseBoundary(TestCase):
    @skipUnless(shutil.which("gcc") or shutil.which("clang"), "B4 probe needs GCC or Clang")
    def test_driver_on_both_sides_of_split(self):
        with tempfile.TemporaryDirectory() as work:
            kit = Path(work)/"old owner"
            sp.run(["bash","build_b4.sh","--profile","owner",kit], cwd=LIB,
                   capture_output=True, check=True, timeout=240)
            for extra in ([], ["--split"]):
                with self.subTest(extra=extra):
                    p = sp.run([sys.executable,"-BS","unify_check.py","--cc","gcc" if shutil.which("gcc") else "clang",
                                "--smoke",*extra,kit], cwd=LIB, check=True,
                               capture_output=True, timeout=120)
                    self.assertIn(b"1 x 11 probes",p.stdout)
                    self.assertFalse(p.stderr)

    def test_missing_boundary_stops_assembly(self):
        with tempfile.TemporaryDirectory() as work:
            d = Path(work)
            for name in ("split_body.c","split_sources.sh","emit_driver.c","native_check.nova"):
                shutil.copyfile(LIB/name,d/name)
            for i,(name,marker) in enumerate((("native_check.nova","let plan = CallBudget"),
                                             ("emit_driver.c","static int compile("))):
                with self.subTest(boundary=marker):
                    source = (LIB/name).read_text()
                    self.assertEqual(source.count(marker),1)
                    (d/name).write_text(source.replace(marker,""))
                    target = d/str(i)
                    target.mkdir()
                    (target/"generator.nova").write_bytes(b"untouched")
                    p = sp.run(["bash","-euc",'source split_sources.sh; split_sources "$1"',
                                "stage",target],cwd=d,capture_output=True,timeout=10)
                    self.assertEqual(p.returncode,2)
                    self.assertEqual((target/"generator.nova").read_bytes(),b"untouched")
                    (d/name).write_text(source)
