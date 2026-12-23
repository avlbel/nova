"""B3. Check string literals with an explicit destination and no Python helper."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).parent / "bootstrap"


class Literals(TestCase):
    def test_reference(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "literals_check.py", "--smoke"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_append(self):
        client = r"""
fn main() -> i32 {
    let source = "\"я\\uD83D\\uDE42\\n\\u0000\" \"\\uD83D\" \"\" 1"
    var tokens = Array<Token>()
    if !scan(source, &mut tokens, 6) { return 1 }
    var out = Array<usize>()
    out.push(256)
    let size = literal_size(source, tokens[0])
    if !size.valid || size.bytes != 8 { return 2 }
    if literal_into(source, tokens[0], &mut out, 8) { return 3 }
    if literal_into(source, tokens[1], &mut out, 9) { return 4 }
    if literal_into(source, tokens[3], &mut out, 9) { return 5 }
    if literal_into(source, tokens[4], &mut out, 9) { return 6 }
    if literal_into(source, tokens[5], &mut out, 9) { return 7 }
    if out.len != 1 || out[0] != 256 { return 8 }
    if !literal_into(source, tokens[0], &mut out, 9) { return 9 }
    if !literal_into(source, tokens[2], &mut out, 9) { return 10 }
    if literal_into(source, tokens[2], &mut out, 8) { return 11 }
    if out.len != 9 || out[1] != 209 || out[2] != 143 { return 12 }
    if out[3] != 240 || out[4] != 159 || out[5] != 153 || out[6] != 130 { return 13 }
    if out[7] != 10 || out[8] != 0 { return 14 }
    return 0
}
"""
        source = "".join(
            (LIB / name).read_text()
            for name in ("lexer.nova", "names.nova", "fields.nova", "literals.nova")
        )
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            file = folder / "sample.nova"
            file.write_text(source + client)
            for args in ([], ["--opt-ir"]):
                with self.subTest(args=args):
                    exe = folder / "literals"
                    sp.run(
                        [
                            sys.executable,
                            "-S",
                            LIB.parent / "nova01.py",
                            file,
                            *args,
                            "-o",
                            exe,
                        ],
                        check=True,
                    )
                    sp.run([exe], check=True, timeout=10)
