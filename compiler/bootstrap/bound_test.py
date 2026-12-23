"""Safety and isolation checks for the optional B4 self-hosting compiler."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

import bind_check
import bind_patch
import tree_host
import verify as v


class Bound(TestCase):
    def test_patch(self):
        with self.assertRaises(ValueError):
            bind_patch.install(v.HERE.parent)
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder / "compiler01.py").write_text("missing hooks")
            with self.assertRaises(ValueError):
                bind_patch.install(folder)

    def test_driver(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "self.nova"
            source.write_text(bind_check.program())
            for cc in ("gcc", "clang"):
                with self.subTest(cc=cc):
                    dst = root / cc
                    cli = tree_host.build(dst, cc, bindings=True)
                    for flags in ([], ["--opt-ir"]):
                        args = ["--library", "--emit-c", *flags, source]
                        got = sp.check_output([sys.executable, "-S", cli, *args])
                        ref = sp.check_output(
                            [sys.executable, "-S", v.HERE.parent / "nova01.py", *args]
                        )
                        self.assertEqual(got, ref)
                    text = root / "outside.nova"
                    for word in ("if", "while"):
                        text.write_text(f"fn f() {{ {word} let x = y {{ return x }} }}")
                        p = sp.run(
                            [
                                sys.executable,
                                "-S",
                                cli,
                                "--library",
                                "--check",
                                "--diagnostics",
                                "json",
                                text,
                            ],
                            capture_output=True,
                        )
                        self.assertEqual(p.returncode, 1)
                        self.assertEqual(json.loads(p.stderr)["code"], "E_B4")
                    # An ordinary B3 module cannot stand in for the B4 module.
                    sp.run(
                        [
                            sys.executable,
                            "-S",
                            "-c",
                            r"""
import tree_adapter as a
s="fn x(a:i32) -> i32 {return a}"
p=a.Parser(s).parse()
assert p.bindings.links.readonly
assert p.bindings.identifier("1:28")==4
old=a._native.parse
a._native.parse=lambda text: old(text)[:7]
try:
    a.Parser(s).parse()
except SystemExit:
    pass
else:
    raise AssertionError("accepted missing table")
""",
                        ],
                        cwd=dst,
                        check=True,
                    )
                    (dst / tree_host.MODULE).rename(root / (cc + ".off"))
                    p = sp.run(
                        [sys.executable, "-S", cli, "--library", "--check", source],
                        capture_output=True,
                    )
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn(b"cannot load Nova parser", p.stderr)
