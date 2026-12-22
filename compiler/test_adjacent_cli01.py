"""CLI boundaries for the optional LLVM neighbor object profile."""

import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

from llvm_backend01 import adjacent, driver
from llvm_native import native_api
from versus_c.llvm01 import adjacent_fields as app
from versus_c.llvm01.stage_cases import sources

ROOT = Path(__file__).parent.resolve()
SRC = sources()["adjacent"]
STANDARD = ("--backend", "llvm", "--library", "--object", "-o", "out.o")
FLAG = "--llvm-neighbor"


class NeighborCLI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.src = self.root / "input.nova"
        self.out = self.root / "out.o"

    def invoke(self, text, *flags, status=0, **env):
        self.src.write_text(text)
        self.out.write_bytes(b"keep")
        p = sp.run(
            [sys.executable, "-S", ROOT / "nova01.py", self.src.name, *flags],
            cwd=self.root,
            env=dict(os.environ, PATH="", **env),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(p.returncode, status, p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)
        self.assertFalse(p.stdout)
        self.assertEqual(self.src.read_text(), text)
        if status:
            self.assertEqual(self.out.read_bytes(), b"keep")
            return p.stderr
        self.assertFalse(p.stderr)
        data = self.out.read_bytes()
        self.assertTrue(data.startswith(b"\x7fELF"))
        return data

    def test_require_library_object(self):
        for args in (
            (),
            ("--backend", "llvm", "--emit-llvm"),
            ("--backend", "llvm", "--object", "-o", "out.o"),
            ("--backend", "llvm", "--library", "--check"),
            (*STANDARD, "--stack-capacity", "10"),
            (*STANDARD, "--partial", "--focus", "work"),
            (*STANDARD[:-1], "input.nova"),
        ):
            with self.subTest(args=args):
                self.invoke(SRC, FLAG, *args, status=2)

    def test_first_error(self):
        try:
            driver.target()
        except ValueError as exc:
            self.skipTest(str(exc))
        env = dict(NOVA_LLVM_LIB=str(self.root / "missing.so"))
        for text in (
            "fn bad(",
            "fn bad()->i32 {return missing()}",
            "fn bad() { var x = Array<i32>() }",
        ):
            opts = (*STANDARD, "--diagnostics=json")
            plain = self.invoke(text, *opts, status=1, **env)
            self.assertIn("code", json.loads(plain))
            self.assertEqual(plain, self.invoke(text, *opts, FLAG, status=1, **env))
        err = self.invoke(SRC, *STANDARD, status=1, **env)
        self.assertEqual(err, self.invoke(SRC, *STANDARD, FLAG, status=1, **env))

    def test_scoped(self):
        try:
            driver.target()
            lib = native_api(names=driver.LIBRARIES)
        except (OSError, ValueError) as exc:
            self.skipTest(str(exc))
        for text in (
            SRC,
            SRC + "fn other() {}",
            SRC.replace("return write", "return read"),
            SRC.replace("items[read + 1]", "items[read + 2]"),
        ):
            plain = self.invoke(text, *STANDARD)
            trial = self.invoke(text, *STANDARD, FLAG)
            self.assertEqual(plain != trial, text == SRC and adjacent.supported(lib))
            self.assertEqual(self.invoke(text, *STANDARD), plain)

    def test_linked_result_and_tail(self):
        try:
            driver.target()
            native_api(names=driver.LIBRARIES)
        except (OSError, ValueError) as exc:
            self.skipTest(str(exc))
        for kind in app.KINDS:
            self.invoke(app.source(kind, "llvm"), *STANDARD, FLAG)
            exe = self.root / "check"
            sp.run(
                ["cc", "-O2", "-x", "c", "-", "-x", "none", self.out, "-o", exe],
                input=app.driver(kind),
                check=True,
                timeout=20,
            )
            # The C harness checks both canaries and the descriptor independently.
            for rows in app.boundaries():
                with self.subTest(kind=kind, length=len(rows)):
                    p = sp.run(
                        [exe, str(len(rows)), "2"],
                        input=rows.tobytes(),
                        capture_output=True,
                        timeout=10,
                    )
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertEqual(p.stdout[16:], app.model(kind, rows).tobytes())
