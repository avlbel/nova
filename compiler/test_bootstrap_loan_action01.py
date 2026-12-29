"""Compile a private B4 checker with the Python front end, without rebuilding a kit."""

import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest import TestCase

from compiler01 import Compiler, Error
from test_bootstrap_expr01 import LIB


class LoanAction(TestCase):
    def test_action_order(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            staged = folder / "test sources"
            sp.run(["bash", "stage_loan.sh", staged], cwd=LIB, check=True, timeout=30)
            source = staged / "bootstrap"
            script = """
                source ./owner_sources.sh
                owner_sources "$1"
                source ./array_sources.sh
                array_sources "$1" owner
            """
            sp.run(["bash", "-euc", script, "stage", folder], cwd=source, check=True, timeout=30)
            raw = (folder / "check.nova").read_text()
            (source / "lexer.c").write_text(Compiler(raw).build(library=True))
            sp.run(["cc", "-std=c11", "-O0", "-pedantic-errors", "native_check_driver.c",
                    "-o", "check"], cwd=source, check=True, timeout=60)
            prefix = ("// Заём\r\n"
                      "fn take(a:&mut Array<usize>,v:usize)->usize{return v}\r\n"
                      "fn bump(a:&mut Array<usize>)->usize{a.push(0)\r\nreturn a.len}\r\n"
                      "fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>){\r\n\t")
            for marked in (
                "x.remove(take(&mut y,@(y).len))",
                "x.truncate(take(&mut y,@((y))[0]))",
                "x.push(take(&mut y,y[@y.len]))",
                "x.remove(take(&mut y,y[bump(@&mut x)]))",
                "x.truncate(take(&mut y,take(&mut z,y[@z.len])))",
                "x.push(take(&mut y,z[0])+bump(&mut y))",
            ):
                with self.subTest(marked=marked):
                    text = prefix + marked.replace("@", "") + "\r\n}\r\n"
                    p = sp.run([source / "check"], input=text.encode(), capture_output=True, timeout=10)
                    self.assertFalse(p.stdout)
                    if "@" not in marked:
                        Compiler(text).build(library=True)
                        self.assertEqual((p.returncode, p.stderr), (0, b""))
                        continue
                    before = prefix + marked.split("@")[0]
                    pos = f"{before.count(chr(10)) + 1}:{len(before) - before.rfind(chr(10))}"
                    start = len(before.encode())
                    with self.assertRaises(Error) as err:
                        Compiler(text).build(library=True)
                    self.assertEqual((err.exception.code, err.exception.pos), ("E_BORROW", pos))
                    self.assertEqual(p.returncode, 2)
                    self.assertEqual(json.loads(p.stderr), dict(code="B4_BORROW", reason="overlap",
                                                               pos=pos, span=[start, start + 1]))
