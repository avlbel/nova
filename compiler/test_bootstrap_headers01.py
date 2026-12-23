"""B3. A client on Nova supplies source and limits, without positions from Python."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
from unittest import TestCase

LIB = Path(__file__).parent / "bootstrap"


class Headers(TestCase):
    def test_reference(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "headers_check.py", "--smoke"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_all_passes(self):
        client = r"""
fn run(source: String, duplicate: bool) -> i32 {
    var tokens = Array<Token>()
    if !scan(source, &mut tokens, 80) { return 1 }
    var codes = Array<usize>()
    var slots = Array<usize>()
    if !index_names(source, &tokens, &mut codes, &mut slots, 80, tokens.len) { return 2 }
    var local = Array<usize>()
    var heads = Array<Header>()
    var fields = Array<Field>()
    let budget = Budget { headers: 2, fields: 2, space: tokens.len }
    var short = Array<usize>()
    short.push(0)
    let small = headers(source, &tokens, &codes, &mut heads, &mut fields,
                        &mut short, &mut local, budget)
    if small.status != 9 || fields.len != 0 || local.len != 0 { return 13 }
    let st = headers(source, &tokens, &codes, &mut heads, &mut fields,
                     &mut slots, &mut local, budget)
    if duplicate {
        if st.status != 2 || st.first != 1 { return 3 }
        if !spells(source, tokens[st.at - 1], "S") { return 4 }
        return 0
    }
    if st.status != 0 || tokens[st.at].kind != 2 { return 5 }
    if heads.len != 2 || fields.len != 2 { return 6 }
    let a = heads[0]
    let b = heads[1]
    if a.name != 1 || a.first != 0 || a.after != 1 || a.body != 0 { return 7 }
    if b.first != 1 || b.after != 2 || b.result == 0 { return 8 }
    if codes[fields[0].name] != codes[fields[1].name] { return 9 }
    if !spells(source, tokens[b.result], "int") { return 10 }
    if !spells(source, tokens[b.body], "{") { return 11 }
    if !spells(source, tokens[b.end - 1], "}") || b.end + 1 != st.at { return 12 }
    let stale = headers(source, &tokens, &codes, &mut heads, &mut fields,
                        &mut slots, &mut local, budget)
    if stale.status != 9 || heads.len != 2 || fields.len != 2 { return 14 }
    return 0
}

fn main() -> i32 {
    let source = "struct S { x: i32 }\nfn f(x: S) -> int[0..1] { let s = \"}\"\nif true { return 1 }\nreturn 0 }"
    let valid = run(source, false)
    if valid != 0 { return valid }
    return run("entity S { key: usize }\nfn S(bad) {}", true)
}
"""
        source = "".join(
            (LIB / name).read_text()
            for name in ("lexer.nova", "names.nova", "fields.nova", "headers.nova")
        )
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            file = folder / "sample.nova"
            file.write_text(source + client)
            for args in ([], ["--opt-ir"]):
                with self.subTest(args=args):
                    exe = folder / "headers"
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
