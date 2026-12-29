"""The research installer must not touch the normal installation or its destination on error."""
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class DualShell(TestCase):
    def test_isolated_failures(self):
        normal = LIB/"owner_sources.sh"
        previous = normal.read_bytes()
        installer = LIB/"dual-shell/build.sh"
        self.assertNotEqual(previous, installer.with_name("owner_sources.sh").read_bytes())
        with TemporaryDirectory() as work:
            folder = Path(work)
            temp = folder/"temporary files"
            temp.mkdir()
            marker = folder/"existing file"
            marker.write_bytes(b"keep")
            env = dict(os.environ, TMPDIR=str(temp))
            for args in (["--unknown","out"],["--with-series","out"],[marker.name],
                         ["--profile","owner","--seed","missing","out"]):
                p = sp.run(["bash",installer,*args], cwd=folder, env=env,
                           capture_output=True, timeout=30)
                self.assertEqual((p.returncode,p.stdout),(2,b""),p.stderr)
                self.assertTrue(p.stderr.startswith(b"usage: bash build_b4.sh"))
                self.assertEqual(list(temp.iterdir()),[])
                self.assertEqual(set(folder.iterdir()),{marker,temp})
                self.assertEqual(marker.read_bytes(),b"keep")
        self.assertEqual(normal.read_bytes(), previous)
