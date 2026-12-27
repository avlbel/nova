"""The name of a build switch remains a literal filename at run time."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class BriefResponses(TestCase):
    def test_packets(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            kit = root / "kit"
            sp.run(["bash", "build_b4.sh", "--profile", "counter", kit], cwd=LIB,
                   check=True, timeout=300, stdout=sp.PIPE)
            (root / "--brief").write_text("fn ok(){}")
            (root / "bad").write_text("fn cycle(){cycle()}")
            refusal = sp.run([kit / "check"], input=(root / "bad").read_bytes(),
                             capture_output=True, timeout=10)
            self.assertEqual(refusal.returncode, 2)
            self.assertIn(b'"code":"B4_CYCLE"', refusal.stderr)
            for i, flags in enumerate((["--brief"], ["--local", "--brief"])):
                app = root / str(i)
                sp.run(["bash", "build_series_check.sh", *flags, kit, app], cwd=LIB,
                       check=True, timeout=120)
                for absent in (False, True):
                    paths = ["--brief", "bad", "absent" if absent else "--brief", "--brief"]
                    expected = b"0\n" + refusal.stderr + (b"1\n" if absent else b"0\n") + b"0\n"
                    p = sp.run([app, *paths], cwd=root, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (int(absent), expected, b""))
