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

    def test_explicit_installation(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cmd = ["bash", LIB/"build_b4.sh","--profile","counter","--with-series"]
            base, phased = root/"old", root/"split steps"
            sp.run([*cmd,base], cwd=root, capture_output=True, check=True, timeout=240)
            sp.run([*cmd,"--split-steps","--seed",base/"emit",phased],
                   cwd=root, capture_output=True, check=True, timeout=240)
            self.assertNotEqual((phased/"emit").read_bytes(),(base/"emit").read_bytes())
            for name in ("check","check-series","prefix.h","c11.sh"):
                self.assertEqual((phased/name).read_bytes(),(base/name).read_bytes())
            for raw in (b"fn f()->usize{return 42}",b"fn f()->bool{return false && f()}"):
                outputs = [sp.run([kit/"emit","--diagnostics=json"],input=raw,
                                  capture_output=True,timeout=10) for kit in (base,phased)]
                a,b = [(v.returncode,v.stdout,v.stderr) for v in outputs]
                self.assertEqual(a,b)
                if b"42" in raw:
                    self.assertEqual((a[0],a[2]),(0,b""))
                    self.assertTrue(a[1])
                else:
                    self.assertEqual(a[:2],(2,b""))
                    self.assertIn(b"B4_CYCLE",a[2])

    def test_install_rejects_bad_options(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            opt = "--split-steps"
            for flags in ([opt],[opt,"--profile","base"],[opt,"--profile","owner",opt],
                          ["--profile","counter",opt+"=1"]):
                with self.subTest(flags=flags):
                    p = sp.run(["bash",LIB/"build_b4.sh",*flags,root/"out"],cwd=root,
                               capture_output=True,timeout=10)
                    self.assertEqual((p.returncode,p.stdout),(2,b""))
                    self.assertIn(opt.encode(),p.stderr)
                    self.assertEqual(list(root.iterdir()),[])
