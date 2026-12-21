"""An explicit native path must not alter ordinary Nova or depend on a C driver."""

import json
import os
from pathlib import Path
import platform
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).parent
PILOT = HERE / "versus_c/llvm01"


@unittest.skipUnless(
    sys.platform == "linux"
    and platform.machine() == "x86_64"
    and sys.maxsize == 2**63 - 1,
    "direct backend requires Linux x86-64 LP64",
)
class BackendTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.src = self.work / "test.nova"
        self.out = self.work / "output"
        self.src.write_text((PILOT / "steps.nova").read_text())
        self.out.write_bytes(b"keep")

    def invoke(self, *args, llvm=True, ok=True, env=None):
        cmd = [sys.executable, "-S", HERE / "nova01.py"]
        if llvm:
            cmd.extend(["--backend", "llvm"])
        missing = str(self.work / "missing")
        p = sp.run(
            [*cmd, *args, self.src],
            cwd=self.work,
            capture_output=True,
            env=env or dict(PATH="", LLD=missing, NOVA_LLVM_LIB=missing),
        )
        self.assertEqual(p.returncode == 0, ok, (cmd, args, p.stderr))
        self.assertNotIn(b"Traceback", p.stderr)
        if ok:
            self.assertEqual(p.stderr, b"")
        else:
            self.assertEqual(p.stdout, b"")
        return p

    def test_graph_commands(self):
        from versus_c.llvm01 import scalar, owner, write

        for name, lower, flags in (
            ("steps", scalar.lower, []),
            ("owner", owner.lower, []),
            ("write", write.lower, ["--library"]),
        ):
            with self.subTest(name=name):
                text = (PILOT / (name + ".nova")).read_text()
                self.src.write_text(text)
                self.assertEqual(self.invoke(*flags, "--check").stdout, b"")
                actual = self.invoke(*flags, "--inspect").stdout
                ref = self.invoke(*flags, "--inspect", llvm=False).stdout
                self.assertEqual(json.loads(actual), json.loads(ref))
                self.assertEqual(
                    self.invoke(*flags, "--emit-llvm").stdout.decode(), lower(text)
                )
        self.assertEqual(self.out.read_bytes(), b"keep")

    def test_capacity(self):
        self.src.write_text((PILOT / "owner.nova").read_text())
        self.invoke("--stack-capacity", "3", "--emit-llvm", "-o", self.out)
        self.assertIn(b"@mmap(ptr null, i64 24", self.out.read_bytes())

    def test_conflicts(self):
        for args in (
            ("--emit-c",),
            ("--library",),
            ("--opt-ir",),
            ("--opt-ranges",),
            ("--no-compact",),
            ("--ir-count",),
            ("--backend", "c11"),
            ("--check", "--object"),
            ("--inspect", "--emit-llvm"),
            ("--stack-capacity", "0"),
            ("--stack-capacity", "2", "--emit-llvm"),
            ("--stack-capacity", "4294967296"),
            ("--stack-capacity", "1", "--stack-capacity", "2"),
        ):
            with self.subTest(args=args):
                self.invoke(*args, "-o", self.out, ok=False)
                self.assertEqual(self.out.read_bytes(), b"keep")
        self.invoke("--object", ok=False)
        for args in (("--emit-llvm",), ("--object",), ("--stack-capacity", "1")):
            self.invoke(*args, "-o", self.out, ok=False, llvm=False)
            self.assertEqual(self.out.read_bytes(), b"keep")

    def test_first_errors(self):
        for text in (
            "fn main()->i32{return missing + other}",
            "fn main()->i32{var a=Array<i32>()\nreturn true}",
            "fn main()->i32{var a=Array<usize>()\nlet b=a\na.push(7)\nreturn 0}",
            "fn main(x:i32)->i32{return x}",
        ):
            self.src.write_text(text)
            first = self.invoke("--check", llvm=False, ok=False).stderr
            self.assertEqual(self.invoke("--check", ok=False).stderr, first)
        for body in (
            "var a=Array<i32>()",
            "var a=Array<usize>()\nvar b=Array<usize>()",
            "if true {var a=Array<usize>()}",
        ):
            self.src.write_text("fn main()->i32{" + body + "\nreturn 0}")
            self.invoke("--check", llvm=False)
            err = self.invoke("--check", ok=False).stderr
            self.assertIn(b"E_LLVM_SCOPE", err)
            self.assertIn(b"main", err)

    def test_previous_output(self):
        before = self.src.read_bytes()
        alias = self.work / "alias"
        alias.symlink_to(self.src)
        for dest in (self.src, alias):
            self.invoke("--emit-llvm", "-o", dest, ok=False)
            self.assertEqual(self.src.read_bytes(), before)
        for args in ((), ("--object",)):
            err = self.invoke(*args, "-o", self.out, ok=False).stderr
            self.assertIn(b"missing", err)
            self.assertEqual(self.out.read_bytes(), b"keep")

    def test_no_external_discovery(self):
        import llvm_native
        from llvm_backend01 import driver

        # Even with no shared library installed, never run a C driver to look for one.
        with (
            patch.dict(os.environ, {"NOVA_LLVM_LIB": ""}),
            patch.object(llvm_native, "find_library", side_effect=AssertionError),
            patch.object(llvm_native.C, "CDLL", side_effect=OSError) as load,
        ):
            with self.assertRaisesRegex(ValueError, "LLVM"):
                driver.write_object("", self.out)
            self.assertGreater(load.call_count, 1)
        self.assertEqual(self.out.read_bytes(), b"keep")

    def test_default_destination_is_source(self):
        self.src = self.work / "a.out"
        text = "fn main()->i32{return 0}"
        self.src.write_text(text)
        self.assertIn(b"overwrite source", self.invoke(ok=False).stderr)
        self.assertEqual(self.src.read_text(), text)

    def test_c11_default(self):
        first = self.invoke("--emit-c", llvm=False)
        other = self.invoke("--backend", "c11", "--emit-c", llvm=False)
        self.assertEqual(first.stdout, other.stdout)
        self.assertIn(b"fn_main", first.stdout)
        self.assertFalse((self.work / "a.out").exists())
