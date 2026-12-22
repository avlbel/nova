"""B2. The caller owns separate stacks. No external runtime or Git required."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).parent / "bootstrap"


class NameIndex(TestCase):
    def test_dictionary(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "names_check.py", "--smoke"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_nova_caller(self):
        source = "".join(
            (LIB / name).read_text() for name in ("lexer.nova", "names.nova")
        )
        client = r"""
fn main() -> i32 {
    let source = "var a = b\r\nvar b = a"
    var stream = Array<Token>()
    if !scan(source, &mut stream, 11) || stream.len != 11 { return 1 }
    var codes = Array<usize>()
    var slots = Array<usize>()
    if index_names(source, &stream, &mut codes, &mut slots, 10, 3) { return 2 }
    if codes.len != 0 || slots.len != 0 { return 3 }
    if index_names(source, &stream, &mut codes, &mut slots, 11, 2) { return 4 }
    if codes.len != 3 || slots.len != 2 { return 5 }
    codes.truncate(0)
    if index_names(source, &stream, &mut codes, &mut slots, 11, 3) { return 6 }
    slots.truncate(0)
    if !index_names(source, &stream, &mut codes, &mut slots, 11, 3) { return 7 }
    if codes.len != 11 || slots.len != 3 { return 8 }
    if codes[5] != 1 || codes[6] != 4 || codes[8] != 2 { return 9 }
    if codes[7] != 0 || codes[9] != 0 || codes[10] != 0 { return 10 }
    let first = stream[codes[8] - 1]
    if first.line != 1 || source.slice_bytes(first.start, first.end) != "a" { return 11 }
    slots.truncate(0)
    if index_names(source, &stream, &mut codes, &mut slots, 11, 3) { return 12 }
    return 0
}
"""
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            file = folder / "sample.nova"
            file.write_text(source + client)
            for args in ([], ["--opt-ir"]):
                with self.subTest(args=args):
                    exe = folder / "names"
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
