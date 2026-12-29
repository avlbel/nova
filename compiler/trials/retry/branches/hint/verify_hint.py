"""Check isolated examples and the two-line reply through the Queue terminal."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

RETRY = Path(os.environ.get("NOVA_RETRY_ROOT", Path(__file__).resolve().parents[2])).resolve(strict=True)
sys.path[:0] = [str(RETRY.parents[1]), str(RETRY / "branches")]

from compiler01 import Compiler
from syntax01 import Error
from hint import build
import round as trial


def stock(text):
    unit = Compiler(text, opt_ranges=True)
    return unit.program, unit.build(library=True)


def rejection(fn, *args):
    try:
        fn(*args)
    except Error as exc:
        return exc.code, exc.pos, exc.message, exc.related
    raise AssertionError("expected rejection")


class HintTests(unittest.TestCase):
    def test_exact_site(self):
        for before, after in (("if true {} else ", " false {}"), ("if true {}else\t", ""),
                              ('if true { let x = "} else if" } else ', " true {} else if false {}"),
                              ("loop { if true {} else ", " false {} }")):
            with self.subTest(before=before):
                text = "fn f() { // } else if\r\n" + before + "if" + after + "\r\n}"
                old = ("E_SYNTAX", f"2:{len(before) + 1}", "expected '{', got 'if'", ())
                self.assertEqual(rejection(stock, text), old)
                self.assertEqual(rejection(build, text, "base"), old)
                new = (*old[:2], old[2] + "\nelse { if … { … } }", ())
                self.assertEqual(rejection(build, text, "hint"), new)

    def test_preserve_first_error(self):
        for body in ("if true if false {}", "if true if false {} else if true {}",
                     "if true {} else // if\nif false {}", "if true {}\nelse if true {}",
                     "if true {} else ifx {}", "if true {} else", "if true {} elseif false {}",
                     'if true {} else "if"', 'let x = "} else if"\nif true if false {}',
                     "while true {} else if true {}", "if true {} else { if true if false {} }",
                     "let a = if true {} else if true {}", "if true {} else { if 1 {} }"):
            with self.subTest(body=body):
                text = "fn f() {\n" + body + "\n}"
                self.assertEqual(rejection(build, text, "hint"), rejection(stock, text))

    def test_related(self):
        text = """fn f() {
    var xs = Array<usize>()
    let ys = xs
    xs.push(3)
}"""
        old = rejection(stock, text)
        self.assertEqual(old[0], "E_MOVE")
        self.assertTrue(old[3])
        self.assertEqual(rejection(build, text, "hint"), old)

    def test_valid(self):
        for text in ("", 'fn f() { let s = "} else if" } // } else if',
                     "fn f() { if true {} else { if false {} } }",
                     "fn f(a: bool, b: i32) -> i32 {\n"
                     "if a { return 1 } else { if b != 0 { return 1/b } else { return 3 } }\n}"):
            with self.subTest(text=text):
                tree, c = stock(text)
                for mode in ("base", "hint"):
                    actual, generated = build(text, mode, with_tree=True)
                    self.assertEqual(vars(actual), vars(tree))
                    self.assertEqual(generated.encode(), c.encode())
                    self.assertEqual(build(text, mode), c)

    def test_depth(self):
        # Isolate parsing from later passes by ending in a syntax error.
        def boundary(fn, *args):
            low, high = 0, sys.getrecursionlimit()
            while low + 1 < high:
                depth = (low + high) // 2
                text = "fn f() {\n" + "if true {\n" * depth + "if true {} else if"
                try:
                    err = rejection(fn, text, *args)
                except RecursionError:
                    high = depth
                else:
                    self.assertEqual(err[:2], ("E_SYNTAX", f"{depth + 2}:17"))
                    self.assertEqual("\n" in err[2], args == ("hint",))
                    low = depth
            return high

        limit = boundary(stock)
        self.assertEqual(boundary(build, "base"), limit)
        self.assertEqual(boundary(build, "hint"), limit)

    def test_terminal(self):
        # Exercise the actual printer, JSONL reader and cached replay on the next edit.
        key = "q24"
        seats = trial.seats()
        seats[key] = (*seats[key][:2], "hint")
        desk = trial.desk
        events = desk.read_log(trial.HERE / "live", key)[:3]
        with TemporaryDirectory() as tmp, patch.object(trial, "build", build), \
                patch.object(trial, "seats", lambda: seats), trial.assigned(key):
            folder = Path(tmp)
            for i, event in enumerate(events):
                with redirect_stdout(StringIO()) as out:
                    desk.terminal(folder, key, event["args"])
                extra = "\nelse { if … { … } }" if i == 1 else ""
                self.assertEqual(out.getvalue(), event["text"] + extra + "\n")
            saved = desk.read_log(folder, key)
            self.assertEqual(len(saved), 3)
            self.assertEqual(desk.replay(key, saved).phase, "update")

    def test_explicit_mode(self):
        self.assertRaises(TypeError, build, "")
        self.assertRaises(ValueError, build, "", "elseif")


if __name__ == "__main__":
    unittest.main()
