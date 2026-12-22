"""Only actual transfer sites are candidates for the later E_MOVE error."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from nova01 import Compiler, Error

SPLIT = """fn split(a: Array<i32>, left: bool) -> usize {
    if left {
        let b = a
    } else {
        let c = a
    }
    return a.len
}
"""
HEADER = "fn f(a: Array<i32>, left: bool) -> usize {\n"
END = "return a.len\n}\n"


def site(pos, name="a", role="move"):
    return dict(name=name, role=role, pos=pos)


def paths(mask):
    """One conditional per level, eight independent leaves."""
    code = ["fn all(a: Array<i32>, x: bool, y: bool, z: bool) -> usize {"]
    expected = []

    def branch(depth, first):
        if depth == 0:
            if mask & (1 << first):
                code.append("let b = a")
                expected.append(site(f"{len(code)}:9"))
            return
        code.append(f"if {'xyz'[depth - 1]} {{")
        branch(depth - 1, first)
        code.append("} else {")
        branch(depth - 1, first + (1 << (depth - 1)))
        code.append("}")

    branch(3, 0)
    code.extend(["return a.len", "}"])
    return "\n".join(code), f"{len(code) - 1}:8", expected


class MoveDiagnostics(unittest.TestCase):
    def sites(self, text, pos, *expected):
        with self.assertRaises(Error) as caught:
            Compiler(text).build(True)
        error = caught.exception
        self.assertEqual((error.code, error.pos), ("E_MOVE", pos))
        self.assertEqual(list(error.related), list(expected))

    def test_eight_leaves(self):
        for mask in range(256):
            with self.subTest(mask=mask):
                source, pos, expected = paths(mask)
                if expected:
                    self.sites(source, pos, *expected)
                else:
                    Compiler(source).build(True)

    def test_exiting_arm_stays_conservative(self):
        text = HEADER + "if left { let b=a\nreturn b.len }\n" + END
        self.sites(text, "4:8", site("2:17"))

    def test_no_sibling_or_duplicate(self):
        # The then arm has already been checked when the else arm fails.
        text = SPLIT.replace("let c = a", "let c = a\n        return a.len")
        self.sites(text, "6:16", site("5:17"))
        text = HEADER + "let b=a\nif left {} else {}\nif left {}\n" + END
        self.sites(text, "5:8", site("2:7"))

    def test_identical_local_names_in_distinct_scopes(self):
        text = (
            HEADER + "if left { let x=Array<i32>()\nlet b=x }\nlet x=a\nreturn x.len\n}"
        )
        Compiler(text).build(True)
        text = text.replace("return x.len", "let c=x\nreturn x.len")
        self.sites(text, "6:8", site("5:7", "x"))

    def test_exclusive_and_shared(self):
        text = "fn f(a: &mut Array<i32>) -> usize {\nlet b=a\nreturn a.len\n}"
        self.sites(text, "3:8", site("2:7"))
        Compiler(text.replace("&mut ", "&")).build(True)

    def test_only_the_requested_name(self):
        text = HEADER + "let x=a\nlet y=x\nreturn x.len\n}"
        self.sites(text, "4:8", site("3:7", "x"))
        self.sites(text.replace("return x", "return a"), "4:8", site("2:7"))

    def test_second_argument(self):
        text = (
            "fn take(x: Array<i32>, y: Array<i32>) {}\n" + HEADER + "take(a, a)\n" + END
        )
        self.sites(text, "3:9", site("3:6"))

    def test_loop_boundary(self):
        text = HEADER + "while left {\n    loop {\n        let b=a\n    }\n}\n" + END
        self.sites(text, "4:15", site("3:5", role="loop"))
        self.sites(
            HEADER + "while left { let b=a }\n" + END, "2:20", site("2:1", role="loop")
        )
        inside = HEADER + "while left { let x=Array<i32>()\nlet b=x\nbreak }\n" + END
        Compiler(inside).build(True)
        self.sites(inside.replace("break", "return x.len"), "4:8", site("3:7", "x"))

    def test_prior_error(self):
        with self.assertRaises(Error) as caught:
            Compiler(HEADER + "let b=a\nmissing()\n" + END).build(True)
        self.assertEqual(caught.exception.code, "E_UNKNOWN")
        self.assertFalse(caught.exception.related)

    def test_three_paths(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            src = folder / "split.nova"
            src.write_bytes(SPLIT.replace("\n", "\r\n").encode())
            out = folder / "out"
            out.write_bytes(b"keep")
            for flags in ([], ["--backend", "llvm"], ["--opt-ir"]):
                for style in ("text", "json"):
                    res = subprocess.run(
                        [
                            sys.executable,
                            "-S",
                            Path(__file__).with_name("nova01.py"),
                            "--library",
                            "--inspect",
                            *flags,
                            f"--diagnostics={style}",
                            src,
                            "-o",
                            out,
                        ],
                        capture_output=True,
                        timeout=15,
                    )
                    self.assertEqual(
                        (res.returncode, res.stdout, out.read_bytes()),
                        (1, b"", b"keep"),
                    )
                    if style == "text":
                        self.assertEqual(
                            res.stderr,
                            f"{src}: 7:12: E_MOVE: use after move: a\n".encode(),
                        )
                    else:
                        self.assertEqual(
                            json.loads(res.stderr),
                            dict(
                                source=str(src),
                                code="E_MOVE",
                                message="use after move: a",
                                pos="7:12",
                                related=[site("3:17"), site("5:17")],
                            ),
                        )
