"""Optional B3 build and negative controls. Requires CPython headers, GCC and Clang."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

import host
import program_check
import tree_host


class TreeCompiler(TestCase):
    def test_driver_last(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "bad"
            with self.assertRaises(sp.CalledProcessError):
                tree_host.build(folder, "false")
            self.assertFalse((folder / "nova01.py").exists())

    def test_own_c_and_no_python_fallback(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            src = root / "parser.nova"
            src.write_text(program_check.program())
            ref = host.build(root / "original", None)
            for cc in ("gcc", "clang"):
                with self.subTest(cc=cc):
                    folder = root / cc
                    cli = tree_host.build(folder, cc)
                    with self.assertRaises(FileExistsError):
                        tree_host.build(folder, cc)
                    # Break the Python path in this private copy before its first import.
                    syntax = folder / "syntax01.py"
                    code = syntax.read_text()
                    anchor = "    def __init__(self, text):\n"
                    self.assertEqual(code.count(anchor), 1)
                    syntax.write_text(
                        code.replace(
                            anchor,
                            anchor
                            + '        raise AssertionError("Python parser used")\n',
                        )
                    )
                    for flags in ([], ["--opt-ir"]):
                        args = ["--library", "--emit-c", *flags, src]
                        old = sp.check_output([sys.executable, "-S", ref, *args])
                        new = sp.check_output([sys.executable, "-S", cli, *args])
                        self.assertEqual(old, new)
                        self.assertIn(b"fn_parse_file(", new)
                    ext = folder / tree_host.MODULE
                    ext.rename(root / (cc + ".off"))
                    cmd = [sys.executable, "-S", cli, "--library", "--check", src]
                    for corrupt in (False, True):
                        if corrupt:
                            ext.write_bytes(b"not an extension")
                        p = sp.run(cmd, capture_output=True)
                        self.assertNotEqual(p.returncode, 0)
                        self.assertIn(b"cannot load Nova parser", p.stderr)
                        self.assertNotIn(b"Traceback", p.stderr)
                    sp.run(
                        [sys.executable, "-S", ref, "--library", "--check", src],
                        check=True,
                    )
