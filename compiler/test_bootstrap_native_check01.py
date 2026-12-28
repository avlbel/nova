"""The separate B4 admission command reports errors without generating C."""

from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class NativeProfile(TestCase):
    def test_from_kit(self):
        with tempfile.TemporaryDirectory() as work:
            kit, check = Path(work) / "kit", Path(work) / "b4-check"
            sp.run(["bash", "build_b4.sh", kit], cwd=LIB, check=True, timeout=240, stdout=sp.PIPE)
            cmd = ["bash", "build_check.sh", kit, check]
            sp.run(cmd, cwd=LIB, check=True, timeout=120)
            original = check.read_bytes()
            p = sp.run(cmd, cwd=LIB, capture_output=True, timeout=20)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(check.read_bytes(), original)
            for source, status in (
                (b"fn f()->i32{return 1}", 0),
                (b"fn f(s:String,l:usize,h:usize)->usize{return s.slice_bytes(l,h).byte(0)}", 2),
                (b"fn f(s:String,h:usize)->usize{return s.slice_bytes(true,h).byte(0)}", 2),
                (b"fn f(s:String,l:usize,h:usize)->usize{"
                 b"return s.slice_bytes(l,h).slice_bytes(0,1).byte_len}", 2),
                (b"fn f(s:String,l:usize,h:usize)->usize{return s.slice_bytes(l,h).len}", 0),
                (b"fn f(s:String,l:usize,h:usize)->usize{return s.slice_bytes(l,h).byte_len}", 0),
                (b"fn f(s:String,l:usize,h:usize)->usize{let t=s.slice_bytes(l,h)\nreturn t.byte(0)}", 0),
                (b"fn f(", 2),
                (b"fn f(){f()}", 2),
                (b"fn f()->usize{return false}", 2),
                (b"fn f(a:&mut Array<usize>){a.push(g(&mut a))}\n"
                 b"fn g(a:&mut Array<usize>)->usize{return a.len}", 2),
                (b"\xf0\x9f", 2),
                (b"", 2),
            ):
                p = sp.run([check], input=source, capture_output=True, timeout=10)
                expect = sp.run([kit / "emit", "--diagnostics=json"], input=source,
                                capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"", expect.stderr))
                self.assertEqual(expect.returncode, status)
                self.assertEqual(bool(expect.stdout), not status)
