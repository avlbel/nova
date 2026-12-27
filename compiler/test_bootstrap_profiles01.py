"""A profile is selected at installation and a trusted emit can reproduce it."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class InstalledProfile(TestCase):
    def test_selection(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            script = ["bash", LIB / "build_b4.sh"]
            base = root / "base"
            sp.run([*script, base], cwd=root, check=True, timeout=240, stdout=sp.PIPE)
            src = (LIB.parent / "versus_c/integration/sensor.nova").read_bytes()
            old = sp.run([base / "emit"], input=src, capture_output=True, timeout=10)
            self.assertEqual((old.returncode, old.stdout), (2, b""))
            self.assertFalse((base / "check").exists())
            for profile in ("owner", "counter"):
                kit = root / ("kit " + profile)
                args = [*script, "--profile", profile, "--seed"]
                sp.run([*args, base / "emit", kit], cwd=root, check=True, timeout=240)
                self.assertEqual(sp.check_output([kit / "check"], input=src, timeout=10), b"")
                body = sp.check_output([kit / "emit"], input=src, timeout=10)
                self.assertIn(b"open_owner(", body)
                self.assertEqual(b"if(t" in body, profile == "owner")
                again = root / ("copy " + profile)
                sp.run([*args, kit / "emit", again], cwd=root, check=True, timeout=240)
                self.assertEqual({p.name: p.read_bytes() for p in kit.iterdir()},
                                 {p.name: p.read_bytes() for p in again.iterdir()})

    def test_invalid_selection(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            dest = root / "dest"
            dest.symlink_to(root / "absent")
            for flags in (["--profile", "counter"], ["--profile", "other"],
                          ["--profile", "owner", "--profile", "counter"]):
                for target in (dest, root, root / "new"):
                    if target.name == "new" and flags == ["--profile", "counter"]:
                        continue
                    p = sp.run(["bash", LIB / "build_b4.sh", *flags, target], cwd=root,
                               capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    self.assertIn(b"usage:", p.stderr)
                    self.assertTrue(dest.is_symlink())
                    self.assertEqual(list(root.iterdir()), [dest])
