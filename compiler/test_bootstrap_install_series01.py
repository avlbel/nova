"""Install a short library checker with the selected B4 profile."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class InstallSeries(TestCase):
    def test_explicit(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            kit, separate = root / "kit with series", root / "separate"
            sp.run(["bash", "build_b4.sh", "--with-series", "--profile", "owner", kit],
                   cwd=LIB, check=True, timeout=300, stdout=sp.PIPE)
            sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"],
                   cwd=kit, check=True, timeout=10)
            self.assertIn("  check-series\n", (kit / "SHA256SUMS").read_text())
            sp.run(["bash", "build_series_check.sh", "--local", "--brief", kit, separate],
                   cwd=LIB, check=True, timeout=120)
            app = kit / "check-series"
            self.assertEqual(app.read_bytes(), separate.read_bytes())
            paths = [LIB.parent / f"versus_c/{k}" for k in ("integration/sensor.nova", "stream/work.nova")]
            self.assertEqual(sp.check_output([app, *paths], cwd=root, timeout=30), b"0\n0\n")
            cases = []
            for index, suffix in enumerate((b"byte_len", b"byte(0)", b"len")):
                path = root / f"view{index}.nova"
                path.write_bytes(b"fn f(s:String,l:usize,h:usize)->usize{return s.slice_bytes(l,h)."
                                 + suffix + b"}")
                cases.append(path)
            reply = sp.check_output([app, *cases], cwd=root, timeout=30).splitlines()
            self.assertEqual(len(reply), 3)
            self.assertEqual((reply[0], reply[2]), (b"0", b"0"))
            self.assertIn(b'"B4_PROFILE"', reply[1])
            # Use this same owner kit to check both the first overlap and clean expressions.
            for script in ("nested_borrow.py", "nested_errors.py", "historical_borrow.py"):
                with self.subTest(script=script):
                    run = sp.run([sys.executable, "-BS", LIB / script, kit], cwd=root,
                                 capture_output=True, timeout=90)
                    self.assertEqual(run.returncode, 0, (run.stdout, run.stderr))

    def test_invalid(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            flag = "--with-series"
            for args in ([flag], [flag, "--profile", "base"], [flag, "--profile", "owner", flag]):
                p = sp.run(["bash", "build_b4.sh", *args, root / "dest"], cwd=LIB,
                           capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                self.assertIn(b"usage:", p.stderr)
                self.assertFalse(list(root.iterdir()))
