"""Check the staged, private receiver path with the independent Python compiler."""

import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest import TestCase

from bootstrap.receiver_stage import stage
from compiler01 import Compiler, Error


class ReceiverPath(TestCase):
    def test_prefix(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            staged = stage(folder / "private")
            script = """
                source ./owner_sources.sh
                owner_sources "$1"
                source ./array_sources.sh
                array_sources "$1" owner
            """
            sp.run(["bash", "-euc", script, "test", folder], cwd=staged, check=True, timeout=30)
            compiler = (folder / "check.nova").read_text()
            for name in ("native_check_driver.c", "probe_arrays.h", "emit_diagnostics.h", "bridge.c"):
                shutil.copyfile(staged / name, folder / name)
            (folder / "lexer.c").write_text(Compiler(compiler).build(library=True))
            sp.run(["cc", "-std=c11", "-O0", "-pedantic-errors", "native_check_driver.c",
                    "-o", "check"], cwd=folder, check=True, timeout=60)
            prefix = ("// Заём\r\n"
                      "fn t(a:&mut Array<usize>,v:usize)->usize{return v}\r\n"
                      "fn c(a:&mut Array<usize>)->usize{return 0}\r\n"
                      "fn f(x:&mut Array<usize>,y:&mut Array<usize>,z:&mut Array<usize>){\r\n\t")
            for marked, code in (
                ("x.remove(y.remove(t(@&mut y,c(&mut x))))", "E_BORROW"),
                ("x.truncate(y.push(t(@&mut y,c(&mut x))))", "E_BORROW"),
                ("y.push((x).remove(t(@&mut x,c(&mut y))))", "E_BORROW"),
                ("x.truncate(t(&mut z,y.truncate(t(@&mut y,c(&mut x)))))", "E_BORROW"),
                ("x.remove(t(&mut y,y.remove(@y.len)))", "E_BORROW"),
                ("x.remove(t(&mut y,(y).remove(c(@&mut x))))", "E_BORROW"),
                ("x.remove(t(&mut y,@y.remove(0)))", "E_BORROW"),
                ("x.remove(t(&mut y,@y.remove(y.len)+absent))", "E_TYPE"),
                ("x.remove(t(&mut y,@y.remove(false)))", "E_TYPE"),
                ("x.remove(t(&mut y,@y.remove(missing())))", "E_UNKNOWN"),
                ("x.push(t(&mut y,x.len)+c(&mut y))", "ok"),
            ):
                with self.subTest(marked=marked):
                    text = prefix + marked.replace("@", "") + "\r\n}\r\n"
                    p = sp.run([folder / "check"], input=text.encode(), capture_output=True, timeout=10)
                    self.assertFalse(p.stdout)
                    if code == "ok":
                        Compiler(text).build(library=True)
                        self.assertEqual((p.returncode, p.stderr), (0, b""))
                        continue
                    before = prefix + marked.split("@")[0]
                    pos = f"{before.count(chr(10)) + 1}:{len(before) - before.rfind(chr(10))}"
                    start = len(before.encode())
                    with self.assertRaises(Error) as err:
                        Compiler(text).build(library=True)
                    self.assertEqual(err.exception.code, code)
                    if code == "E_BORROW":
                        self.assertEqual(err.exception.pos, pos)
                    self.assertEqual(p.returncode, 2)
                    self.assertEqual(json.loads(p.stderr), dict(code="B4_BORROW", reason="overlap",
                                                               pos=pos, span=[start, start + 1]))

            # A later callee can fail first in Python. Preserve the earlier B4
            # coordinate even if the callee is changed back to a valid one.
            from bootstrap.receiver_forward import cases
            for name, raw, expected in cases():
                with self.subTest(dependency=name, expected=expected):
                    with self.assertRaises(Error) as err:
                        Compiler(raw.decode()).build(library=True)
                    self.assertEqual(err.exception.code, expected)
                    p = sp.run([folder / "check"], input=raw, capture_output=True, timeout=10)
                    self.assertEqual((p.returncode, p.stdout), (2, b""))
                    self.assertEqual(json.loads(p.stderr), dict(code="B4_BORROW", reason="overlap",
                                                               pos="3:30", span=[147, 148]))
