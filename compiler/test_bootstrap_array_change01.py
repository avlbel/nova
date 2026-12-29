"""Existing Array<usize> operators in the private B4 profile."""
from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class ArrayChange(TestCase):
    def test_change(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            seed, stage, kit=folder/"base",folder/"private",folder/"kit"
            sp.run(["bash","build_b4.sh",seed],cwd=LIB,check=True,timeout=300,stdout=sp.PIPE)
            sp.run(["bash","stage_array.sh",stage],cwd=LIB,check=True,timeout=30)
            sp.run(["bash",stage/"bootstrap/build_b4.sh","--profile","owner","--with-series",
                    "--seed",seed/"emit",kit],check=True,timeout=320)
            sp.run(["python3","-BS","array_limits.py",kit],cwd=LIB,check=True,timeout=120,stdout=sp.PIPE)
            for name in ("scores","owner","stack_loop","resize"):
                path=LIB.parent/("examples/v01" if name=="scores" else "versus_c/llvm01")
                raw=(path/(name+".nova")).read_bytes()
                exe=folder/name
                unit=sp.check_output(["bash",kit/"c11.sh","--diagnostics=json"],input=raw,timeout=10)
                sp.run(["cc","-std=c11","-pedantic-errors","-x","c","-","-o",exe],
                       input=unit+b"\nint main(void){return fn_main();}\n",check=True,timeout=30)
                self.assertEqual(sp.check_output([exe],timeout=10),b"")
            alias=b"fn bump(a:&mut Array<usize>)->usize{a.push(0)\nreturn 0}\n"
            for op in (b"remove",b"truncate"):
                call=b"a."+op
                for code,raw in (
                    (b"B4_PROFILE",b"fn f(a:&Array<usize>){"+call+b"(0)}"),
                    (b"B4_PROFILE",b"fn f(a:&mut Array<i32>){"+call+b"(0)}"),
                    (b"B4_BORROW",alias+b"fn f(a:&mut Array<usize>){"+call+b"(bump(&mut a))}"),
                ):
                    p=sp.run([kit/"check"],input=raw,capture_output=True,timeout=10)
                    self.assertEqual((p.returncode,p.stdout),(2,b""))
                    self.assertIn(code,p.stderr)
                    q=sp.run([kit/"emit","--diagnostics=json"],input=raw,capture_output=True,timeout=10)
                    self.assertEqual((q.returncode,q.stdout,q.stderr),(2,b"",p.stderr))
