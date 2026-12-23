"""B3 pilot. The parser sees complete token streams and returns source indices."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).parent / "bootstrap"


class FieldLists(TestCase):
    def test_reference(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "fields_check.py", "--smoke"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_two_scopes(self):
        source = "".join(
            (LIB / name).read_text()
            for name in ("lexer.nova", "names.nova", "fields.nova")
        )
        client = r"""
fn main() -> i32 {
    let source = "struct S { x: A }\nfn f(x: &Array<A>, x: B) {}"
    var stream = Array<Token>()
    if !scan(source, &mut stream, 40) { return 1 }
    var codes = Array<usize>()
    var slots = Array<usize>()
    if !index_names(source, &stream, &mut codes, &mut slots, 40, 16) { return 2 }
    var fields = Array<Field>()
    var marks = Array<usize>()
    let a = field_list(source, &stream, &codes, true, 3, &mut fields, &mut marks, 2, 40)
    if a.status != 0 || a.at != 7 || fields.len != 1 { return 3 }
    if fields[0].name != 3 || fields[0].begin != 5 || fields[0].end != 6 { return 4 }
    let b = field_list(source, &stream, &codes, false, 11, &mut fields, &mut marks, 2, 40)
    if b.status != 2 || b.first != 11 || b.at != 20 || b.split { return 5 }
    if codes[3] != codes[b.first] || codes[b.first] != codes[b.at - 1] { return 6 }
    if stream[b.at].line != 2 || stream[b.at].column != 21 { return 7 }
    let bounds = "int[000..18446744073709551615] int[1..18446744073709551616] int[٢..0] int[2..0"
    var numbers = Array<Token>()
    if !scan(bounds, &mut numbers, 32) { return 8 }
    let top = range_type(bounds, &numbers, 0)
    if top.status != 0 || top.at != 7 { return 9 }
    let max = range_bound(bounds, numbers[5])
    if !max.valid || max.value != 18446744073709551615 { return 10 }
    let overflow = range_type(bounds, &numbers, 7)
    if overflow.status != 10 || overflow.first != 7 || overflow.at != 13 { return 11 }
    let reversed = range_type(bounds, &numbers, 14)
    if reversed.status != 11 || reversed.first != 14 || reversed.at != 21 { return 12 }
    let missing = range_type(bounds, &numbers, 21)
    if missing.status != 14 || missing.at != 27 { return 13 }
    return 0
}
"""
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            file = folder / "sample.nova"
            file.write_text(source + client)
            for args in ([], ["--opt-ir"]):
                with self.subTest(args=args):
                    exe = folder / "fields"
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
