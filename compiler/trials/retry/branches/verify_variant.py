"""Check the two explicit grammar variants in memory, without a C toolchain."""
import json
import os
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
RETRY = Path(os.environ.get("NOVA_RETRY_ROOT", HERE.parent)).resolve(strict=True)
sys.path[:0] = [str(RETRY.parents[1]), str(RETRY)]

from cards import digest, edit, source
from compiler01 import Compiler
from diagnostics01 import all_nodes
from syntax01 import Error, Parser
from variant import ElseIfParser, MAX_DEPTH, build


def stock(text):
    return Compiler(text, opt_ranges=True).build(library=True)


def rejection(fn, *args):
    try:
        fn(*args)
    except Error as e:
        return e.code, e.pos, e.message, e.related
    raise AssertionError("expected rejection")


class VariantTests(unittest.TestCase):
    def equivalent(self, text, explicit):
        # Paired examples put every AST token in the same column.
        self.assertEqual(ElseIfParser(text).parse().functions, Parser(explicit).parse().functions)
        self.assertEqual(rejection(build, text, "base"), rejection(stock, text))
        c = build(text, "elseif")
        self.assertEqual(c, stock(explicit))
        return c

    def test_chain(self):
        text = """fn f(a: bool, b: i32) -> i32 {
    if a { return 1 } else   if b != 0 && 1/b > 0 { return 2 } else   if b == 0 { return 3 } else { return 4 }
}"""
        explicit = """fn f(a: bool, b: i32) -> i32 {
    if a { return 1 } else { if b != 0 && 1/b > 0 { return 2 } else { if b == 0 { return 3 } else { return 4 } } }
}"""
        self.assertIn('"zero divisor","2:43"', self.equivalent(text, explicit))
        self.assertEqual(self.equivalent(text.replace("\n", "\r\n"), explicit), stock(explicit))

    def test_binding_and_fallthrough(self):
        common = """entity Item {
    key: usize
    id: usize
}
fn f(a: bool, h: Item?) -> usize {
    let store = Store<Item>(1)
"""
        tail = "\n    return 3\n}"
        self.equivalent(
            common + "    if a { return 0 } else   if let x = store[h] && x.id != 0 { return x.id }" + tail,
            common + "    if a { return 0 } else { if let x = store[h] && x.id != 0 { return x.id } }" + tail,
        )

    def test_nested_loop(self):
        self.equivalent(
            """fn f(a: bool, b: bool) {
    loop {
        if a { break } else   if b {
            if a { return } else   if b { continue } else { break }
        } else { return }
    }
}""",
            """fn f(a: bool, b: bool) {
    loop {
        if a { break } else { if b {
            if a { return } else { if b { continue } else { break } }
        } else { return } }
    }
}""",
        )

    def test_original_syntax(self):
        for text in ("", 'fn f() { let s = "else if" } // else if', 'fn f() { if true {} else {} }',
                     source("Q", -1).decode(), source("W", -1).decode()):
            for mode in ("base", "elseif"):
                self.assertEqual(build(text, mode), stock(text))
        with self.assertRaises(ValueError):
            build("", "unknown")
        with self.assertRaises(TypeError):
            build("")

    def test_original_rejections(self):
        for statement in (
            "if true {} else return", "if true {} else loop {}", "if true {} else while false {}",
            "if true {} else\nif false {}", "if true {}\nelse if true {}", "if true {} else // ...\nif false {}",
            "while true {} else if false {}", "loop {} else if false {}", "else if false {}",
            "if a if b {}", "if true {} else {} else if false {}", "if 1 {}", "let x = unknown",
        ):
            with self.subTest(statement=statement):
                text = "fn f() { " + statement + " }"
                expected = rejection(stock, text)
                for mode in ("base", "elseif"):
                    self.assertEqual(rejection(build, text, mode), expected)

    def test_chain_rejections(self):
        for statement, code, token in (
            ("if true {} else if 1 { let y = missing }", "E_TYPE", "1"),
            ("if true {} else if {}", "E_SYNTAX", "{"),
            ("if true {} else if false return", "E_SYNTAX", "return"),
            ("if true {} else if false {} else return", "E_SYNTAX", "return"),
            ("if true {} else if false {} else {} else {}", "E_SYNTAX", "else"),
            ("if true {} else if false { let y = missing }", "E_TYPE", "missing"),
            ("if true {} else if false { let y = 1 } else { let z = y }", "E_TYPE", "y"),
            ("if true {} else if false {} let y = 2", "E_SYNTAX", "let"),
        ):
            with self.subTest(statement=statement):
                text = "fn f() {\n    " + statement + "\n}"
                self.assertEqual(rejection(build, text, "elseif")[:2],
                                 (code, f"2:{statement.rindex(token)+5}"))
        text = """fn f(a: bool) -> i32 {
    var xs = Array<usize>()
    if a { return 1 } else   if !a { let ys = xs }
    xs.push(3)
    return 0
}"""
        expected = rejection(stock, text.replace("else   if !a { let ys = xs }", "else { if !a { let ys = xs } }"))
        self.assertEqual(expected, ("E_MOVE", "4:5", "use after move: xs",
                                    ({"role": "move", "pos": "3:47", "name": "xs"},)))
        self.assertEqual(rejection(build, text, "elseif"), expected)

    def test_ordinary_depth(self):
        # Parse only. A wrapper around each call to Parser.block halves this limit.
        levels = min(600, sys.getrecursionlimit() * 3 // 5)
        text = "fn f() {\n" + "if true {\n" * levels + "}\n" * (levels + 1)
        for parser in (Parser, ElseIfParser):
            nodes = all_nodes(parser(text).parse().functions["f"][3])
            self.assertEqual(sum(node.op == "if" for node in nodes), levels)

    def test_depth(self):
        start, link = "if false {}", " else if false {}"
        full = start + link * MAX_DEPTH
        build("fn f() {\n" + full + "\n" + full + "\n}", "elseif")
        extra = "fn f() {\n" + full + link * 1000 + "\n}"
        self.assertEqual(rejection(build, extra, "elseif"),
                         ("E_SYNTAX", f"2:{len(full)+7}", f"else if nesting exceeds {MAX_DEPTH}", ()))
        nested = "fn f() {\nif false {} else if true {\n" + full + "\n}\n}"
        self.assertEqual(rejection(build, nested, "elseif")[:2],
                         ("E_SYNTAX", f"3:{len(full)-len(link)+7}"))

    def test_archive(self):
        rows = json.loads((RETRY / "syntax/results.json").read_text())["pairs"]
        self.assertEqual([row["seat"] for row in rows], ["p00", "p15", "p16", "p17"])
        for row in rows:
            with self.subTest(seat=row["seat"]):
                events = (RETRY / "live" / (row["seat"] + ".jsonl")).read_text().splitlines()
                text, retry = [edit("Q", source("Q", -1), json.loads(e)["args"][1]).decode()
                               for e in events[1:3]]
                # Independent reference, with exactly the archived whitespace.
                lines = text.splitlines(keepends=True)
                indent = " " * 16
                lines[58:61] = [indent + "} else {\n", indent + "    " + lines[58][23:],
                                "    " + lines[59], "    " + lines[60], lines[60]]
                explicit = "".join(lines)
                self.assertEqual([digest(s.encode()) for s in (text, explicit, retry)], row["module_sha256"])
                expected = ("E_SYNTAX", "59:24", "expected '{', got 'if'", ())
                self.assertEqual(rejection(build, text, "base"), expected)
                self.assertEqual(rejection(stock, text), expected)
                old, fixed = stock(explicit), stock(retry)
                self.assertEqual([digest(c.encode()) for c in (old, fixed)], row["generated_c_sha256"])
                self.assertEqual(build(retry, "elseif"), fixed)
                self.assertEqual(build(retry, "base"), fixed)

                # Remap only the reference. No masking of trap positions.
                reference = Parser(explicit).parse()
                for node in all_nodes(list(reference.functions.values())):
                    node.pos = original_position(node.pos)
                parsed = ElseIfParser(text).parse()
                self.assertEqual(parsed.functions, reference.functions)
                self.assertEqual(parsed.records, reference.records)
                self.assertEqual(parsed.entities, reference.entities)
                expected_c = re.sub(r'"(\d+:\d+)"', lambda m: '"' + original_position(m[1]) + '"', old)
                actual = build(text, "elseif")
                self.assertEqual(actual, expected_c)
                self.assertNotEqual(actual, old)
                self.assertNotEqual(actual, fixed)
                self.assertEqual(rejection(stock, text), expected)


def original_position(pos):
    """Inverse of the archived Queue indentation and two inserted lines."""
    line, column = map(int, pos.split(":"))
    if line <= 58:
        return pos
    if line == 60:
        return f"59:{column+3}"
    if line == 61:
        return f"60:{column-4}"
    if line >= 64:
        return f"{line-2}:{column}"
    raise AssertionError(pos)


if __name__ == "__main__":
    unittest.main()
