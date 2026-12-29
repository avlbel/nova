"""Compile the shared B4 checker with the Python front end, without rebuilding a kit."""

import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest import TestCase

from compiler01 import Compiler, Error
from test_bootstrap_expr01 import LIB


class LoanAction(TestCase):
    def test_action_order(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            script = """
                source ./owner_sources.sh
                owner_sources "$1"
                source ./array_sources.sh
                array_sources "$1" owner
            """
            sp.run(["bash", "-euc", script, "stage", folder], cwd=LIB, check=True, timeout=30)
            raw = (folder / "check.nova").read_text()
            for name in ("native_check_driver.c", "probe_arrays.h", "emit_diagnostics.h", "bridge.c"):
                shutil.copyfile(LIB / name, folder / name)
            (folder / "lexer.c").write_text(Compiler(raw).build(library=True))
            sp.run(["cc", "-std=c11", "-O0", "-pedantic-errors", "native_check_driver.c",
                    "-o", "check"], cwd=folder, check=True, timeout=60)
            prefix = ("// Заём\r\n"
                      "fn take(a:&mut Array<usize>,v:usize)->usize{return v}\r\n"
                      "fn bump(a:&mut Array<usize>)->usize{a.push(0)\r\nreturn a.len}\r\n"
                      "fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>){\r\n\t")
            # @ marks the B4 conflict. # marks the first Python error only
            # when it differs. Retain the LHS unless the RHS is proven.
            cases = [(expr, "E_BORROW") for expr in (
                "x.remove(take(&mut y,@(y).len))",
                "x.truncate(take(&mut y,@((y))[0]))",
                "x.push(take(&mut y,y[@y.len]))",
                "x.remove(take(&mut y,y[bump(@&mut x)]))",
                "x.truncate(take(&mut y,take(&mut z,y[@z.len])))",
                "x.push(take(&mut y,z[0])+bump(&mut y))",
                "x[take(&mut y,@(y).len)]=0",
                "x[0]=take(&mut y,@(y).len)",
                "x[take(&mut y,(y).len)]=take(&mut x,@x.len)",
                "x[take(&mut y,(y).len)]=take(&mut x,@(x)[0])",
                "x[take(&mut y,@(y).len)]=take(&mut x,#x.len+0)",
                "x[take(&mut y,@(y).len)]=take(&mut x,y.len)",
            )]
            cases.extend([
                ("x[take(&mut y,@(y).len)]=#false", "E_TYPE"),
                ("x[take(&mut y,@(y).len)]=#missing()", "E_UNKNOWN"),
            ])

            def position(before):
                return f"{before.count(chr(10)) + 1}:{len(before) - before.rfind(chr(10))}"

            close = "\r\n}\r\n"
            suffix = "fn a()->usize{return b()}\r\nfn b()->usize{return false}\r\n"
            items = [(expr + close, code) for expr, code in cases]
            # Forward calls in later functions are irrelevant. A later call
            # inside f can still make Python visit b before the assignment.
            for read in ("x.len", "x[0]"):
                lhs = "x[take(&mut y,(y).len)]=take(&mut x,"
                items.extend([
                    (lhs + "@" + read + ")" + close + suffix, "E_BORROW"),
                    (lhs + "@" + read + ")" + close + "".join(
                        reversed(suffix.replace("false", "0").splitlines(True))), "E_BORROW"),
                    (lhs.replace("(y)", "@(y)") + read + ")\r\nb()" + close
                     + suffix.replace("false", "#false"), "E_TYPE"),
                ])

            for marked, code in items:
                with self.subTest(marked=marked):
                    text = prefix + marked.replace("@", "").replace("#", "")
                    p = sp.run([folder / "check"], input=text.encode(), capture_output=True, timeout=10)
                    self.assertFalse(p.stdout)
                    if "@" not in marked:
                        Compiler(text).build(library=True)
                        self.assertEqual((p.returncode, p.stderr), (0, b""))
                        continue
                    before = prefix + marked.split("@")[0]
                    pos = position(before)
                    python = position(prefix + marked.split("#")[0].replace("@", "")) if "#" in marked else pos
                    start = len(before.encode())
                    with self.assertRaises(Error) as err:
                        Compiler(text).build(library=True)
                    self.assertEqual((err.exception.code, err.exception.pos), (code, python))
                    self.assertEqual(p.returncode, 2)
                    self.assertEqual(json.loads(p.stderr), dict(code="B4_BORROW", reason="overlap",
                                                               pos=pos, span=[start, start + 1]))
