"""Install the optional Array operations and reject a mismatched batch checker."""
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class InstallArray(TestCase):
    def test_explicit_choice(self):
        with TemporaryDirectory() as work:
            folder=Path(work)
            dest=folder/"kit with spaces"
            for flags in ([],["--profile","base"],["--profile","owner","--array-shrink"]):
                p=sp.run(["bash","build_b4.sh","--array-shrink",*flags,dest],
                         cwd=LIB,capture_output=True,timeout=10)
                self.assertEqual((p.returncode,p.stdout),(2,b""))
                self.assertFalse(dest.exists())
                self.assertIn(b"usage:",p.stderr)
            sp.run(["bash","build_b4.sh","--profile","counter","--with-series",
                    "--array-shrink","--split-check","--split-steps","--pack-columns",dest],
                   cwd=LIB,check=True,stdout=sp.PIPE,timeout=420)
            sp.run(["sha256sum","-c","--strict","--quiet","SHA256SUMS"],cwd=dest,check=True)
            correct=folder/"series"
            for flags in (["--split-check"],["--array-shrink"],["--array-shrink","--split-check"]):
                with self.subTest(flags=flags):
                    p=sp.run(["bash","build_series_check.sh",*flags,"--local","--brief",dest,correct],
                             cwd=LIB,capture_output=True,timeout=90)
                    if len(flags)==1:
                        self.assertEqual(p.returncode,1)
                        self.assertIn(b"differ",p.stderr)
                        self.assertFalse(correct.exists())
                    else:
                        self.assertEqual((p.returncode,p.stdout,p.stderr),(0,b"",b""))
                        self.assertEqual(correct.read_bytes(),(dest/"check-series").read_bytes())
            source=LIB.parent/"versus_c/llvm01/resize.nova"
            bad=folder/"wrong-type.nova"
            bad.write_text("fn f(a:&mut Array<i32>){a.truncate(0)}")
            p=sp.run([correct,source,bad,source],capture_output=True,timeout=10)
            self.assertEqual((p.returncode,p.stderr),(0,b""))
            self.assertEqual(p.stdout,b'0\n{"code":"B4_PROFILE","reason":"body","pos":"1:4","span":[3,4]}\n0\n')
            self.assertFalse(list(folder.glob(".nova-*")))
