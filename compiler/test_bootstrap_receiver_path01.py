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

    def test_pair_positions(self):
        import sys
        sp.run([sys.executable, "-BS", "-c", """
import receiver_path_order as trial
from unittest.mock import patch

def simulate(b, second=80, peak=100):
    # All second launches are faster by the same fraction in both variants.
    t = {"A": 100, "B": b}
    raw = {"A": 100, "B": peak}
    pairs = {x+y: (t[x], t[y]*second//100, raw[x], raw[y]) for x, y in trial.ORDERS}
    with patch.object(trial, "ROUNDS", 4):
        rows = [trial.FIELDS] + [list(map(str, (*k, *pairs[k[-1]]))) for k in trial.schedule(12)]
        data = trial.decode(iter(rows), 12)
        for corrupt in (rows[:-1], [rows[0], rows[2], rows[1], *rows[3:]]):
            try:
                trial.decode(iter(corrupt), 12)
            except (ValueError, AssertionError):
                pass
            else:
                raise AssertionError("corrupt schedule")
    return trial.stats(data["check", "owner-clang"])

s = simulate(100)
assert s["AB"] == s["AA"] == s["BB"] == 0.8 and s["BA"] == 1.25
assert s["matched1"] == s["matched2"] == s["self1"] == s["self2"] == 1
assert s["A_ns"] == s["B_ns"] == 90 and s["ratio_below1"] == 4
assert trial.repeated([s, s]) == ("-", "lower")
slow = simulate(120, 110)
assert trial.repeated([slow, slow]) == ("1,2", "higher")
assert trial.repeated([slow, s]) == ("-", "-")
edge = simulate(110, 100, 110)
assert trial.flags(edge) == "-"
assert trial.repeated([edge, slow]) == ("-", "-")
assert trial.flags(simulate(100, 100, 111)) == "RSS"
assert trial.flags(simulate(100, 100, 0)) == "RSS"
assert trial.response("sixteen", "B")[1] == trial.response("emit", "B")[2]*16
"""], cwd=Path(__file__).parent / "bootstrap", check=True, timeout=30)
