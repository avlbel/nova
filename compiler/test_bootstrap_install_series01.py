"""Install a short library checker with the selected B4 profile."""

from pathlib import Path
import subprocess as sp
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
