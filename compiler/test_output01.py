"""An existing destination must not name the input, even through a hard link."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("nova01.py").resolve()
VALID = b"fn main()->i32{return 0}\n"


class OutputTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.src = self.root / "source.nova"
        self.src.write_bytes(VALID)
        self.dst = self.root / "a.out"

    def link_source(self):
        try:
            self.dst.hardlink_to(self.src)
        except OSError as exc:
            self.skipTest(f"hard links unavailable: {exc}")

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-S", CLI, self.src, *args],
            cwd=self.root,
            capture_output=True,
            env=dict(os.environ, PATH=""),
        )

    def test_alias(self):
        for backend, modes in (
            ([], ["--emit-c", "--inspect", None]),
            (["--backend", "llvm"], ["--emit-llvm", "--inspect", "--object", None]),
        ):
            for mode in modes:
                for args in (
                    [[mode, "-o", self.dst]] if mode else [[], ["-o", self.dst]]
                ):
                    with self.subTest(backend=backend, args=args):
                        # Each subcase starts with a fresh pair even on failure.
                        self.dst.unlink(missing_ok=True)
                        self.src.write_bytes(VALID)
                        self.link_source()
                        p = self.invoke(*backend, *args)
                        self.assertEqual(p.returncode, 2, p.stderr)
                        self.assertEqual(p.stdout, b"")
                        self.assertIn(b"would overwrite source", p.stderr)
                        self.assertTrue(self.src.samefile(self.dst))
                        self.assertEqual(self.src.read_bytes(), VALID)

    def test_not_writing(self):
        self.link_source()
        for backend in ([], ["--backend", "llvm"]):
            self.assertEqual(
                self.invoke(*backend, "--check", "-o", self.dst).returncode, 0
            )
            p = self.invoke(*backend, "--inspect")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(b'"main"', p.stdout)
            self.assertEqual(self.src.read_bytes(), VALID)
            self.assertTrue(self.src.samefile(self.dst))

    def test_distinct_outputs(self):
        for mode in ("--emit-c", "--inspect"):
            dest = self.root / mode[2:]
            for existing in (False, True):
                if existing:
                    dest.write_bytes(VALID)
                p = self.invoke(mode, "-o", dest)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(dest.read_bytes(), self.invoke(mode).stdout)
                self.assertEqual(self.src.read_bytes(), VALID)

    def test_source_error_order(self):
        self.link_source()
        invalid = b"fn main()->i32{return missing}"
        self.src.write_bytes(invalid)
        first = self.invoke("--emit-c")
        self.assertIn(b"missing", first.stderr)
        self.assertEqual(self.invoke("--emit-c", "-o", self.dst).stderr, first.stderr)
        native = self.invoke("--backend", "llvm", "--emit-llvm", "-o", self.dst)
        self.assertEqual(native.returncode, 2)
        self.assertIn(b"would overwrite source", native.stderr)
        self.assertEqual(self.src.read_bytes(), invalid)

    def test_loop_diagnostic(self):
        link = self.root / "loop"
        try:
            link.symlink_to(link.name)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        p = self.invoke("--emit-c", "-o", link)
        self.assertNotEqual(p.returncode, 0)
        self.assertNotIn(b"Traceback", p.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.src.read_bytes(), VALID)
