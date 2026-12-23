"""B3. Check postorder layout, per-parse limits, and reused stack storage."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).parent / "bootstrap"
EXPR = ("lexer", "names", "fields", "literals", "expr")


def client_test(test, fragments, client):
    source = "".join((LIB / (name + ".nova")).read_text() for name in fragments)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        file = folder / "sample.nova"
        file.write_text(source + client)
        for args in ([], ["--opt-ir"]):
            with test.subTest(args=args):
                exe = folder / "sample"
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


class Expressions(TestCase):
    def test_reference(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "expr_check.py", "--smoke"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_client(self):
        client_test(
            self,
            EXPR,
            r"""
fn main() -> i32 {
    let source = "f(x + y * z)[i].w\na < b == c\nR{ k: 3 }"
    var tokens = Array<Token>()
    if !scan(source, &mut tokens, 28) { return 1 }
    var codes = Array<usize>()
    var slots = Array<usize>()
    if !index_names(source, &tokens, &mut codes, &mut slots, 28, 28) { return 2 }
    var nodes = Array<Expr>()
    var stack = Array<Pending>()
    let e = expression(source, &tokens, &codes, 0, false, &mut nodes, &mut stack, 10, 3)
    if e.status != 0 || e.at != 13 || nodes.len != 10 || stack.len != 3 { return 3 }
    if nodes[4].kind != 12 || nodes[4].data != 5 || nodes[5].data != 3 { return 4 }
    if nodes[6].kind != 11 || nodes[6].count != 2 || nodes[8].kind != 10 { return 5 }
    if nodes[9].kind != 9 || nodes[9].data != 12 { return 6 }
    let record = expression(source, &tokens, &codes, 20, false, &mut nodes, &mut stack, 12, 1)
    if record.status != 0 || record.at != 26 || nodes.len != 12 { return 7 }
    if nodes[10].label != 22 || nodes[11].kind != 8 { return 8 }
    let cond = expression(source, &tokens, &codes, 20, true, &mut nodes, &mut stack, 13, 0)
    if cond.status != 0 || cond.at != 21 || nodes[12].kind != 4 { return 9 }
    let bad = expression(source, &tokens, &codes, 14, false, &mut nodes, &mut stack, 20, 1)
    if bad.status != 22 || bad.at != 18 || stack.len != 3 { return 10 }
    if nodes[4].data != 5 || nodes[10].label != 22 { return 11 }
    return 0
}
""",
        )
