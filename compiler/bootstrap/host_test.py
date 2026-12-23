"""Optional integration checks. Needs CPython headers and both C compilers."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

import host
from verify import HERE


class PrivateBuild(TestCase):
    def test_replace_exact_original(self):
        syntax = (HERE.parent / "syntax01.py").read_text()
        changed = syntax.replace("self.items = []", "self.items = list()")
        with self.assertRaises(ValueError):
            host.rewrite(changed)
        changed = syntax.replace("depth = 0", "depth = +0")
        with self.assertRaisesRegex(ValueError, "review changed"):
            host.rewrite(changed)

        changed = syntax.replace("_tail.finditer", "tokens.finditer")
        with self.assertRaisesRegex(ValueError, "review changed"):
            host.rewrite(changed)

    def test_failed_build_has_no_driver(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "failed"
            with self.assertRaises(sp.CalledProcessError):
                host.build(folder, "false")
            self.assertFalse((folder / "nova01.py").exists())

    def test_regeneration_and_missing_extension(self):
        source = HERE / "lexer.nova"
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            ref = host.build(folder / "python", None)
            for cc in ("gcc", "clang"):
                with self.subTest(cc=cc):
                    dst = folder / cc
                    cli = host.build(dst, cc)
                    with self.assertRaises(FileExistsError):
                        host.build(dst, cc)
                    for flags in ([], ["--opt-ir"]):
                        args = ["--library", "--emit-c", *flags, source]
                        control = sp.check_output([sys.executable, "-S", ref, *args])
                        result = sp.check_output([sys.executable, "-S", cli, *args])
                        self.assertEqual(control, result)
                        self.assertGreater(len(control), 1000)
                    (dst / host.MODULE).rename(folder / (cc + ".off"))
                    flags = ["--library", "--check", source]
                    p = sp.run([sys.executable, "-S", cli, *flags], capture_output=True)
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn(host.MODULE.encode(), p.stderr)
                    self.assertNotIn(b"Traceback", p.stderr)
                    self.assertFalse((dst / host.MODULE).exists())
                    sp.run([sys.executable, "-S", ref, *flags], check=True)
                    sp.run(
                        [sys.executable, "-S", HERE.parent / "nova01.py", *flags],
                        check=True,
                    )
