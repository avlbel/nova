"""Non-void direct calls as statements in the separate experimental B4 kit."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class DiscardResults(TestCase):
    def test_kit(self):
        with tempfile.TemporaryDirectory() as work:
            seed, kit = Path(work) / "base", Path(work) / "candidate"
            sp.run(["bash", "build_b4.sh", seed], cwd=LIB, check=True, timeout=240, stdout=sp.PIPE)
            sp.run(["bash", "build_discard.sh", seed, kit], cwd=LIB, check=True, timeout=240)
            raw = b"fn f()->usize{return 1}\nfn g(){f()}"
            p = sp.run([seed / "emit", "--diagnostics=json"], input=raw, capture_output=True, timeout=10)
            self.assertEqual(p.returncode, 2)
            self.assertIn(b'"reason":"type_mismatch"', p.stderr)
            for source, code in (
                (raw, 0),
                ((LIB.parent / "versus_c/llvm01/probe.nova").read_bytes(), 0),
                (b"fn f(a:usize)->usize{return a}\nfn g(){f(false)}", 2),
                (b"fn f()->usize{return 1}\nfn g()->usize{f()}", 2),
                (b"fn f(a:&mut Array<usize>){a.push(false)}", 2),
            ):
                p = sp.run([kit / "check"], input=source, capture_output=True, timeout=10)
                q = sp.run([kit / "emit", "--diagnostics=json"], input=source,
                           capture_output=True, timeout=10)
                self.assertEqual((p.returncode, q.returncode), (code, code))
                self.assertEqual((p.stdout, p.stderr), (b"", q.stderr))
                self.assertEqual(bool(q.stdout), code == 0)
