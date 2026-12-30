"""The stream ABI belongs to the opt-in C11 host, not to ordinary Nova functions."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

from nova01 import Compiler

HERE = Path(__file__).resolve().parent
CLI = HERE/"nova01.py"
SOURCE = """struct State { count: usize
delta: i32
ready: bool }
fn start() -> State { return State { count: 0, delta: 1, ready: true } }
fn feed(a: State, b: &Array<usize>, c: &mut Array<usize>) -> State {
    return a
}
fn finish(x: State, y: &mut Array<usize>) -> usize { return 0 }
"""


class Stream(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.src = self.root/"поток с пробелами.nova"
        self.src.write_text(SOURCE, encoding="utf-8")

    def cli(self, *args, status=0, no_cc=True):
        env = dict(os.environ)
        if no_cc:
            env["PATH"] = ""
        p = sp.run([sys.executable, "-BS", CLI, self.src, *args], cwd=self.root, env=env,
                   capture_output=True, timeout=30)
        self.assertEqual(p.returncode, status, p.stderr)
        if status:
            self.assertFalse(p.stdout)
            self.assertNotIn(b"Traceback", p.stderr)
            return p.stderr
        self.assertFalse(p.stderr)
        return p.stdout

    def test_check_and_inspect(self):
        self.assertEqual(self.cli("--stream","--check"), b"")
        for extra in ([], ["--compact-json"], ["--opt-ranges"], ["--opt-ir"]):
            self.assertEqual(self.cli("--stream","--inspect",*extra),
                             self.cli("--library","--inspect",*extra))
        self.assertFalse((self.root/"a.out").exists())

    def test_emit(self):
        code = self.cli("--stream","--emit-c")
        self.assertEqual(code, self.cli("--library","--emit-c") + b"\n" +
                         (HERE/"stream01.h").read_bytes())
        out = self.root/"test.c"
        self.assertFalse(self.cli("--stream","--emit-c","-o",out))
        self.assertEqual(out.read_bytes(), code)

    def test_program(self):
        for name, result in [("wc", b"1 2 4098\n"), ("crlf", b"a"*4095+b"\n\xff")]:
            self.src.write_bytes((HERE/"alpha"/(name+".nova")).read_bytes())
            args = ["-o","tool"] if name=="wc" else []
            self.cli("--stream",*args,no_cc=False)
            path = self.root/("tool" if args else "a.out")
            run = sp.run([path], input=b"a"*4095+b"\r\n\xff", capture_output=True, timeout=5)
            self.assertEqual((run.returncode,run.stdout,run.stderr), (0,result,b""))

    def test_no_reserved_names(self):
        text = "fn start() -> i32 { return 0 }\nfn main() -> i32 { return start() }"
        self.src.write_text(text)
        self.assertEqual(self.cli("--emit-c").decode(),Compiler(text).build())
        self.assertFalse(self.cli("--check"))
        self.assertFalse(self.cli("--library","--check"))

    def test_empty_state_and_parameter_names(self):
        text = """struct State {}
fn start() -> State { return State {} }
fn feed(finish: State, out: &Array<usize>, data: &mut Array<usize>) -> State {
    if out.len > 0 { data.push(out[0]) }
    return finish
}
fn finish(feed: State, input: &mut Array<usize>) -> usize { return 0 }
"""
        self.src.write_text(text)
        flags = ["--opt-ir","--ir-fusion","stream","--ir-split","--ir-count","--ir-sum"]
        self.assertEqual(self.cli("--stream","--emit-c",*flags),
                         self.cli("--library","--emit-c",*flags) + b"\n" +
                         (HERE/"stream01.h").read_bytes())

    def test_moved_lines_crlf(self):
        bad = "// α\n\n" + SOURCE.replace("b: &Array","b: &mut Array")
        self.src.write_bytes(bad.replace("\n","\r\n").encode())
        for mode in ([],["--opt-ir"],["--opt-ranges"]):
            err = self.cli("--stream","--check","--diagnostics=json",*mode,status=1)
            self.assertEqual((json.loads(err)["code"],json.loads(err)["pos"]), ("E_STREAM","7:1"))

    def test_modes(self):
        for flags in [("--library","--check"), ("--inspect","--partial"),
                      ("--check","--backend","llvm"), ("--stream","--check")]:
            with self.subTest(flags=flags):
                self.assertIn(b"--stream", self.cli("--stream",*flags,status=2))

    def test_input_protected(self):
        for path in (self.root/"alias", self.root/"a.out"):
            if path.name=="alias":
                path.symlink_to(self.src)
                args = ["--emit-c","-o",path]
            else:
                os.link(self.src, path)
                args = []
            self.assertIn(b"would overwrite source", self.cli("--stream",*args,status=2))
            self.assertEqual(self.src.read_text(), SOURCE)

    def test_profile(self):
        def edit(old, new):
            self.assertEqual(SOURCE.count(old),1)
            return SOURCE.replace(old,new)

        errors = [
            ("", "EOF", "State"),
            (SOURCE+ "fn main() -> i32 { return 0 }", "9:1", "main"),
            (edit("fn start", "fn init"), "EOF", "start"),
            (edit("fn feed", "fn consume"), "EOF", "feed"),
            (edit("fn finish", "fn stop"), "EOF", "finish"),
            (edit("start()", "start(x: usize)"), "4:1", "start"),
            (edit("b: &Array", "b: &mut Array"), "5:1", "feed"),
            (edit("c: &mut Array", "c: &Array"), "5:1", "feed"),
            (edit("y: &mut Array", "y: &Array"), "8:1", "finish"),
            (edit("b: &Array<usize>", "b: &Array<i32>"), "5:1", "feed"),
            (edit("-> usize", "-> i32"), "8:1", "finish"),
            (edit("-> usize", "-> int[0..125]"), "8:1", "finish"),
            (edit("count: usize", "count: int[0..10]"), "1:1", "State"),
            (edit("struct State { count", "entity State { key: usize\ncount")
             .replace("count: 0", "key: 1, count: 0"), "1:1", "State"),
            ("struct X { k: usize }\n"+edit("count: usize", "count: X")
             .replace("count: 0","count: X { k: 0 }"), "2:1", "State"),
        ]
        for text, pos, why in errors:
            with self.subTest(pos=pos,source=text[:125],why=why):
                self.src.write_text(text)
                self.cli("--library","--check")
                err = json.loads(self.cli("--stream","--emit-c","--diagnostics=json",status=1))
                self.assertEqual((err["pos"], err["code"],err["related"]), (pos,"E_STREAM",[]))
                self.assertIn(why,err["message"])

    def test_source_error_first(self):
        self.src.write_text(SOURCE.replace("fn feed","fn unused").replace("return a","return bad()"))
        flags = ["--diagnostics=json","--check"]
        err = self.cli("--stream",*flags,status=1)
        self.assertEqual(err, self.cli("--library",*flags,status=1))
        self.assertEqual(json.loads(err)["code"],"E_UNKNOWN")

    def test_no_partial_output(self):
        self.src.write_text(SOURCE.replace("fn start","fn init"))
        out = self.root/"preserved"
        out.write_bytes(b"untouched")
        for args in (["--emit-c"],["--inspect"],[]):
            err = self.cli("--stream",*args,"-o",out,status=1)
            self.assertIn(b"E_STREAM",err)
            self.assertEqual(out.read_bytes(), b"untouched")


if __name__ == "__main__":
    unittest.main()
