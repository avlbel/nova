"""Local stack owners in the opt-in autonomous B4 library compiler."""

from pathlib import Path
import re
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LocalOwner(TestCase):
    def test_owner(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            seed, kit = root / "base", root / "kit"
            sp.run(["bash", "build_b4.sh", seed], cwd=LIB, check=True, timeout=240, stdout=sp.PIPE)
            sp.run(["bash", "build_owner.sh", seed, kit], cwd=LIB, check=True, timeout=240)
            doc = (LIB / "LOCAL_OWNER.md").read_text()
            owner, move, loan = re.findall(r"^`{3}nova\n(.*?)^`{3}$", doc, re.M | re.S)
            driver, = re.findall(r"^`{3}c\n(.*?)^`{3}$", doc, re.M | re.S)
            pair = ("fn pair(n:usize)->usize{\nvar first=Array<usize>()\n"
                    "first.push(n)\nif n==0 {return first[0]}\n"
                    "var second=Array<usize>()\nsecond.push(n+1)\nreturn first[0]+second[0]\n}")
            start = "fn f(){\nvar a=Array<usize>()\nvar b=Array<usize>()\n"
            def many(size):
                return start+"".join(f"let v{i}:usize=0\n" for i in range(size-2))+"}"

            accepted = owner,pair,many(256)
            refused = (move,loan,"fn f(){var v=Array<i32>()}",many(257),
                       start+"var other=Array<usize>()}",
                       "fn f(x:bool){if x {var a=Array<usize>()} else {var b=Array<usize>()}}",
                       "fn f(x:bool){var a=Array<usize>()\nif x {var b=Array<usize>()}}",
                       start+"a[false]=b[true]}")
            for text in (*accepted,*refused):
                raw = text.encode()
                check = sp.run([kit / "check"], input=raw, capture_output=True, timeout=10)
                emit = sp.run([kit / "emit", "--diagnostics=json"], input=raw,
                              capture_output=True, timeout=10)
                self.assertEqual((check.returncode, check.stdout, check.stderr),
                                 (emit.returncode, b"", emit.stderr))
                self.assertEqual(check.returncode, 0 if text in accepted else 2)
                self.assertEqual(bool(emit.stdout), text in accepted)
                if text == pair:
                    release = b"leave_frame(&owner2.frame);\nleave_frame(&owner.frame);"
                    self.assertIn(release,emit.stdout)
            pair_unit = sp.check_output(["bash",kit/"c11.sh"],input=pair.encode(),timeout=10)
            main = b"\nint main(void){return fn_pair(0)!=0 || fn_pair(3)!=7 || fn_pair(1)!=3;}\n"
            exe = root/"pair"
            sp.run(["cc","-std=c11","-pedantic-errors","-DNOVA_CAP=1","-x","c","-","-o",exe],
                   input=pair_unit+main,check=True,timeout=30)
            sp.run([exe],check=True,capture_output=True,timeout=10)
            unit = sp.check_output(["bash", kit / "c11.sh"], input=owner.encode(), timeout=10)
            self.assertIn(b'open_owner(0,"8:5")', unit)
            self.assertIn(b'open_owner(1,"27:9")', unit)
            exe = root / "owner"
            sp.run(["cc", "-std=c11", "-pedantic-errors", "-DNOVA_CAP=4", "-x", "c", "-", "-o", exe],
                   input=unit + driver.encode(), check=True, timeout=30)
            self.assertEqual(sp.check_output([exe], timeout=10), b"3\n3\n")
            self.assertEqual(sp.check_output([exe, "2", "2"], timeout=10), b"3014\n3014\n")
