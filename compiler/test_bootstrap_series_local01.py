"""Private per-module mappings must not change B4 library decisions."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class LocalScratch(TestCase):
    def test_driver(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            kit, app = root / "kit", root / "series"
            sp.run(["bash", "build_b4.sh", "--profile", "owner", kit],
                   cwd=LIB, check=True, timeout=300, stdout=sp.PIPE)
            cmd = ["bash", "build_series_check.sh", "--local", "--cc", "gcc", kit, app]
            sp.run(cmd, check=True, cwd=LIB, timeout=120)
            cases = [b"", b"fn ok(){}", b"fn cycle(){cycle()}", b"fn broken(",
                     b"fn ok(){}".ljust(131072), b" " * 131073, b"\xff", b"?" * 131072]
            # tokens uses (len+2) cells of 40 bytes. Straddle the mapping threshold.
            cases += [b"fn f(){}".ljust(n) for n in (407, 408)]
            cases += [b"".join(b"fn f%d(){}\n" % i for i in range(1200))]
            paths, rows = [], []
            for i, raw in enumerate(cases):
                path = root / str(i)
                path.write_bytes(raw)
                paths.append(path)
                p = sp.run([kit / "check"], input=raw, capture_output=True, timeout=20)
                self.assertIn(p.returncode, (0, 2))
                self.assertFalse(p.stdout)
                self.assertEqual(bool(p.stderr), bool(p.returncode))
                rows.append(b'{"status":%d,"error":%s}\n' %
                            (p.returncode, p.stderr.rstrip() or b"null"))
            for order in ([10, 4, 2, 1] * 4, [*range(len(paths)), 4, 1, 0, 3, 10]):
                p = sp.run([app, *(paths[i] for i in order)], capture_output=True, timeout=30)
                self.assertEqual((p.returncode, p.stdout, p.stderr),
                                 (0, b"".join(rows[i] for i in order), b""))
