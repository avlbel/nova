"""The Nova lexer and profile must work even outside a Git checkout."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

LIB = Path(__file__).parent / "bootstrap"


class Bootstrap(unittest.TestCase):
    def test_subset(self):
        sp.run(
            [sys.executable, "-S", "-m", "unittest", "subset_test"],
            cwd=LIB,
            check=True,
            capture_output=True,
        )

    def test_lex_and_parse(self):
        p = sp.run(
            [sys.executable, "-S", "verify.py", "--smoke"],
            cwd=LIB,
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_nova_caller(self):
        # The token array and all checks below are in Nova, with no C adapter.
        client = r"""
fn main() -> i32 {
    let source = "\"ёж\"//ж\r\n(\nname)"
    var out = Array<Token>()
    if !scan(source, &mut out, 7) { return 1 }
    if out.len != 7 { return 2 }
    if out[0].end != 6 || out[1].kind != 1 || out[1].column != 8 { return 3 }
    if out[2].line != 2 || out[3].line != 3 || out[3].column != 1 { return 4 }
    if source.slice_bytes(out[3].start, out[3].end) != "name" { return 5 }
    if out[5].kind != 1 || out[6].kind != 2 { return 6 }
    if scan("", &mut out, 7) || out.len != 7 { return 7 }
    out.truncate(0)
    if scan(source, &mut out, 6) || out.len != 6 { return 8 }
    out.truncate(0)
    if !scan("", &mut out, 2) || out.len != 2 { return 9 }
    return 0
}
"""
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            src = folder / "sample.nova"
            src.write_text((LIB / "lexer.nova").read_text() + client)
            sp.run(
                [
                    sys.executable,
                    "-S",
                    LIB.parent / "nova01.py",
                    src,
                    "-o",
                    folder / "example",
                ],
                check=True,
            )
            sp.run([folder / "example"], check=True, timeout=10)
