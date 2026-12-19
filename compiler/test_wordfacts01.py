"""Bounds and refusals for the opt-in word analysis."""

import unittest
from pathlib import Path
from nova01 import Error
from test_effects01 import trapped
from test_native01 import execute
from versus_c.bits.words import WordCompiler
from versus_c.bits.facts import analyze, interval

EXAMPLE = (Path(__file__).parent / "versus_c/bits/facts.nova").read_text()


def comparison(body, params="xs: &Array<usize>, x: usize", extra=""):
    text = "fn get(" + params + ") -> usize {\n" + body + "\n}\n" + extra
    code, info = analyze(text)
    return code, info["get"]


class WordFacts(unittest.TestCase):
    def test_examples(self):
        old = WordCompiler(EXAMPLE)
        old.build(True)
        self.assertIn("index_of(", old.done["bucket"])
        self.assertIn('"overflow"', old.done["size"])
        code, info = analyze(EXAMPLE)
        for k in ("size", "bucket", "narrow"):
            self.assertFalse(info[k]["may_trap"])
        self.assertTrue(info["short"]["may_trap"])
        self.assertTrue(info["argument"]["may_trap"])
        self.assertEqual(info["narrow"]["word_facts"]["calls"][0]["range"], [0, 8])
        self.assertEqual(info["bucket"]["word_facts"]["indices"][0]["action"], "proved")
        self.assertEqual(info["short"]["word_facts"]["indices"][0]["action"], "keep")
        self.assertIn("index_of(", code.split(" fn_short(")[1])
        self.assertEqual(info["bucket"]["reads"], old.info["bucket"]["reads"])

    def test_dominance(self):
        for cond in (
            "xs.len >= 65",
            "xs.len > 64",
            "65 <= xs.len",
            "65 == xs.len",
            "xs.len > 64 && x > 0",
        ):
            code, info = comparison("if " + cond + " { return xs[popcount(x)] }\nreturn 0")
            self.assertNotIn("index_of(", code.split(" fn_get(")[1])
            self.assertFalse(info["may_trap"])
        code, info = comparison("if xs.len < 65 { return 0 } else { return xs[popcount(x)] }")
        self.assertFalse(info["may_trap"])
        code, info = comparison(
            "if xs.len >= 65 { if x == 0 { return xs[popcount(x)] } }\nreturn xs[popcount(x)]"
        )
        self.assertEqual(code.split(" fn_get(")[1].count("index_of("), 1)
        self.assertTrue(info["may_trap"])

    def test_refusals(self):
        for cond, expr, params in (
            ("xs.len >= 64", "popcount(x)", "xs: &Array<usize>, x: usize"),
            ("xs.len > 64 || x == 1", "popcount(x)", "xs: &Array<usize>, x: usize"),
            ("ys.len > 64", "popcount(x)", "xs: &Array<usize>, ys: &Array<usize>, x: usize"),
            ("xs.len > 64", "rotate_left(x,1)", "xs: &Array<usize>, x: usize"),
            ("xs.len > 64", "popcount(x)", "xs: &mut Array<usize>, x: usize"),
        ):
            _, info = comparison("if " + cond + " { return xs[" + expr + "] }\nreturn 0", params)
            self.assertTrue(info["may_trap"])
        _, info = comparison(
            "if xs.len > 64 { return xs[popcount(x)] }\nreturn 0",
            extra="fn popcount(x: usize) -> usize { return x }",
        )
        self.assertTrue(info["may_trap"])
        with self.assertRaisesRegex(Error, "expected usize"):
            analyze("fn bad() -> usize { return popcount(true) }")

    def test_exact_failures(self):
        data = "size_t d[65]={0}; Array_0_usize xs={.len=64,.data=d};"
        new, _ = analyze(EXAMPLE)
        base = WordCompiler(EXAMPLE).build(True)
        for call, why in (
            ("fn_short(&xs,0)", "index out of range"),
            ("xs.len=65; fn_argument(&xs,0)", "zero divisor"),
        ):
            before = trapped(base, data + call)
            self.assertEqual(before[0], -6)
            self.assertIn(why.encode(), before[1])
            self.assertEqual(trapped(new, data + call), before)
        expr = "return xs[popcount(1 / x)]"
        new, _ = comparison(expr)
        rc, msg = trapped(new, data + "xs.len=0; fn_get(&xs,0)")
        self.assertEqual(rc, -6)
        self.assertIn(b"zero divisor", msg)

    def test_disjoint_write_falls_back(self):
        text = "fn bad(x: usize) -> int[70..85] { return popcount(1 / x) }"
        code, info = analyze(text)
        self.assertEqual(code, WordCompiler(text).build(True))
        self.assertIn("fallback", info["bad"]["word_facts"])
        self.assertIn(b"zero divisor", trapped(code, "fn_bad(0)")[1])
        self.assertIn(b"range int[70..85]", trapped(code, "fn_bad(1)")[1])

    def test_intervals(self):
        from versus_c.bits.check import expected

        for width in (32, 64):
            largest = (1 << width) - 1
            points = sorted(
                {
                    *range(33),
                    largest,
                    *(1 << i for i in range(width)),
                    *(largest ^ (1 << i) for i in range(width)),
                }
            )
            model = [expected(x, 0, width) for x in points]
            for j, name in enumerate(("popcount", "leading_zeros", "trailing_zeros")):
                for i, low in enumerate(points):
                    smallest, biggest = width, 0
                    for k in range(i, len(points)):
                        smallest = min(smallest, model[k][j])
                        biggest = max(biggest, model[k][j])
                        a, b = interval(name, (low, points[k]))
                        self.assertLessEqual(a, smallest)
                        self.assertGreaterEqual(b, biggest)
        with self.assertRaises(ValueError):
            interval("popcount", (2, 1))

    def test_composed_and_partial(self):
        text = """fn parse(x: usize) -> int[0..7] { return popcount(x % 256) }
fn both(x: usize) -> int[0..7] { return popcount(popcount(x)) }
fn ratio(x: usize) -> usize { return 7 / popcount(x) }
fn positive(x: usize) -> usize {
    if x > 0 { return 7 / popcount(x) }
    return 0
}
"""
        code, info = analyze(text)
        self.assertTrue(info["parse"]["may_trap"])
        self.assertTrue(info["ratio"]["may_trap"])
        self.assertFalse(info["positive"]["may_trap"])
        self.assertFalse(info["both"]["may_trap"])
        base = WordCompiler(text).build(True)
        for expr, err in (("fn_parse(255)", b"range int[0..7]"), ("fn_ratio(0)", b"zero divisor")):
            before = trapped(base, expr)
            self.assertIn(err, before[1])
            self.assertEqual(trapped(code, expr), before)
        execute(
            code,
            """int main(void) {
            if (fn_positive(0) || fn_positive(7)!=2 || fn_parse(127)!=7) abort();
            if (fn_both(SIZE_MAX)!=1 || fn_both(0)) abort();
            return 0;
        }""",
        )

    def test_earlier_effects_and_control_flow(self):
        for text in (
            "while xs.len >= 65 { return xs[popcount(x)] }\nreturn 0",
            "if x == 0 || xs.len < 65 { return 0 } else { return xs[popcount(x)] }",
            "if xs.len != 65 { return 0 } else { return xs[popcount(x)] }",
        ):
            _, info = comparison(text)
            self.assertFalse(info["may_trap"])
        code, info = comparison(
            "let n = 1 / x\nif xs.len >= 65 { return xs[popcount(n)] }\nreturn 0"
        )
        self.assertTrue(info["may_trap"])
        self.assertEqual(info["word_facts"]["indices"][0]["action"], "proved")
        self.assertIn(b"zero divisor", trapped(code, "Array_0_usize a={0}; fn_get(&a,0)")[1])
        _, info = comparison("if xs.len >= 65 { return xs[popcount(xs[x])] }\nreturn 0")
        self.assertTrue(info["may_trap"])
        self.assertEqual(info["word_facts"]["indices"][0]["action"], "proved")

    def test_isolation(self):
        text = "fn get(x: usize) -> usize { return x }"
        base = WordCompiler(text)
        self.assertEqual(analyze(text), (base.build(True), base.info))
        text = "entity Key { key: usize }\n" + EXAMPLE
        code, info = analyze(text)
        self.assertEqual(code, WordCompiler(text).build(True))
        self.assertEqual(info["bucket"]["word_facts"]["fallback"], "entity-module")
        text = (
            "fn popcount(x: usize) -> usize { return x }\n"
            "fn count(x: usize) -> usize { return leading_zeros(x) }\n"
            "fn keep(x: usize) -> usize { return popcount(x)+1 }"
        )
        code, info = analyze(text)
        self.assertNotIn("word_facts", info["keep"])
        self.assertTrue(info["keep"]["may_trap"])
        self.assertIn(b"overflow", trapped(code, "fn_keep(SIZE_MAX)")[1])

    def test_timed_bodies(self):
        from versus_c.bits.factkernels import lower, source, TASKS

        for task in TASKS:
            text = source(task, "base")
            self.assertEqual(text, source(task, "facts"))
            a = lower("base", text)
            b = lower("facts", text)
            self.assertEqual(a.count("index_of(") - b.count("index_of("), int(task == "bucket"))
            self.assertEqual(a.count('"overflow"') - b.count('"overflow"'), int(task == "size"))
            self.assertEqual(
                a.count('"range int[0..65]"') - b.count('"range int[0..65]"'), int(task == "size")
            )

    def test_effectful_argument_once(self):
        text = """fn step(state: &mut Array<usize>) -> usize {
    state[0] = state[0] + 1
    return state[0]
}
fn probe(xs: &Array<usize>, state: &mut Array<usize>) -> usize {
    if xs.len >= 65 { return xs[popcount(step(state))] }
    return 0
}
"""
        code, info = analyze(text)
        self.assertEqual(info["probe"]["writes"], ["state"])
        self.assertTrue(info["probe"]["may_trap"])
        self.assertEqual(info["probe"]["word_facts"]["indices"][0]["action"], "proved")
        driver = """int main(void) {
            size_t d[65]={0}, n=2;
            d[2]=111;
            Array_0_usize xs={.len=64,.data=d}, state={.len=1,.data=&n};
            if (fn_probe(&xs,&state) || n!=2) abort();
            xs.len=65;
            if (fn_probe(&xs,&state)!=111 || n!=3) abort();
            return 0;
        }"""
        for c in (WordCompiler(text).build(True), code):
            execute(c, driver)
