"""Install independently phased B4 applications without changing the existing choices."""
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
from unittest import TestCase, skipUnless

from test_bootstrap_expr01 import LIB


class InstalledChecks(TestCase):
    def test_profile_and_repetition(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            opt = "--split-check"
            for cmd in ([opt],[opt,"--profile","base"],["--profile","owner",opt,opt],
                        [opt+"=1","--profile","counter"]):
                with self.subTest(cmd=cmd):
                    p = sp.run(["bash",LIB/"build_b4.sh",*cmd,folder/"out"],capture_output=True,timeout=10)
                    self.assertEqual((p.returncode,p.stdout),(2,b""))
                    self.assertIn(opt.encode(),p.stderr)
                    self.assertEqual(list(folder.iterdir()),[])

    @skipUnless(shutil.which("gcc") or shutil.which("clang"), "B4 needs a C compiler")
    def test_split_check_alone(self):
        cc = "gcc" if shutil.which("gcc") else "clang"
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            plain,split = root/"plain",root/"phased"
            cmd = ["bash",LIB/"build_b4.sh","--profile","owner","--cc",cc,"--with-series"]
            sp.run([*cmd,plain],check=True,capture_output=True,timeout=240)
            sp.run([*cmd,"--split-check","--seed",plain/"emit",split],
                   check=True,capture_output=True,timeout=240)
            for name in ("emit","prefix.h","c11.sh"):
                self.assertEqual((plain/name).read_bytes(),(split/name).read_bytes())
            for name in ("check","check-series"):
                self.assertNotEqual((plain/name).read_bytes(),(split/name).read_bytes())
            for folder,option in ((plain,[]),(split,["--split-check"])):
                dest = root/("fresh "+folder.name)
                sp.run(["bash",LIB/"build_series_check.sh",*option,"--local","--brief",
                        "--cc",cc,folder,dest],check=True,capture_output=True,timeout=90)
                self.assertEqual(dest.read_bytes(),(folder/"check-series").read_bytes())
                raw = b"fn f()->bool{return false && f()}"
                p = sp.run([folder/"check"],input=raw,capture_output=True,timeout=10)
                self.assertEqual((p.returncode,p.stdout),(2,b""))
                self.assertIn(b"recursive_call",p.stderr)
