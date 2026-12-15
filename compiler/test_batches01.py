"""Regression cases for guarded, nested buffer reservations."""

from pathlib import Path
import unittest

from nova01 import Compiler
import test_ranges01

LINES = (Path(__file__).parent / "versus_c/study/lines.nova").read_text()


def reuse():
    declarations = (
        "        var ends = Array<usize>()\n        var text = Array<usize>()"
    )
    return LINES.replace(
        declarations, "        ends.truncate(0)\n        text.truncate(0)"
    ).replace("    while i < n", declarations + "\n    while i < n")


class BatchTests(unittest.TestCase):
    execute = test_ranges01.RangeTests.execute

    def test_exact_reservations(self):
        for src in (LINES, reuse()):
            c = Compiler(src, opt_ranges=True)
            fast = c.build(True).split("size_t fn_run(")[1]
            self.assertEqual(
                c.info["run"]["reservations"], {"ends": "8", "text": "(8 * (v_w + 3))"}
            )
            self.assertIn("return slow_run", fast)
            self.assertEqual(fast.count('"batch"'), 2)
            self.assertNotIn(".len+1,", fast)
            self.assertEqual(fast.count("index_of("), 3)
            self.assertIn('"overflow"', fast)  # guarded j-1 still checked
            self.assertNotIn("slow_run", Compiler(src).build(True))

    def test_fallback_does_not_change_traps(self):
        for src in (LINES, reuse()):
            # At w=62 the upper estimate is 520, actual usage is only 508.
            self.execute(
                src,
                """
                assert(fn_run(4,11,62)==slow_run(4,11,62));
                assert(fn_run(0,SIZE_MAX,SIZE_MAX)==0);
                assert(fn_run(3,16777217,2)==slow_run(3,16777217,2));
            """,
            )
            self.execute(src, "fn_run(1,0,63);", "stack capacity")
            self.execute(src, "fn_run(1,SIZE_MAX,1);", "overflow")

    def test_differential(self):
        for src in (LINES, reuse()):
            self.execute(
                src,
                """
            for (size_t w=0; w<=62; ++w)
                for (size_t n=0; n<=32; ++n)
                    assert(fn_run(n,16777216,w)==slow_run(n,16777216,w));
            """,
            )

    def test_dynamic_index_keeps_trap(self):
        self.execute(
            LINES.replace("text[pos]", "text[pos + 1]"),
            "fn_run(3,1,7);",
            "index out of range",
        )

    def test_reject_uncertain_loops(self):
        for old, new in [
            ("k = k + 1", "k = k + 2"),
            ("k = k + 1", "if k == 1 { continue }\n                k = k + 1"),
            ("text.push(65", "k = 0\n                text.push(65"),
            ("ends.push(text.len)", "ends.push(0)\n            ends.push(text.len)"),
            ("score + text[pos]", "score + score + text[pos]"),
            ("pos = pos - 1", "pos = pos - 2"),
            ("score + text[pos]", "score + text[pos] * 18446744073709551615"),
            ("ends.push(text.len)", "ends.push(text.len)\n            text.remove(0)"),
            ("var j: usize = 0", "let alias = &text\n        var j: usize = 0"),
        ]:
            with self.subTest(new=new):
                src = LINES.replace(old, new)
                self.assertEqual(
                    Compiler(src, opt_ranges=True).build(True),
                    Compiler(src).build(True),
                )

    def test_no_reset_no_hoist(self):
        # Without the clear, the required length includes the OUTER loop.
        src = reuse().replace("text.truncate(0)", "")
        c = Compiler(src, opt_ranges=True)
        c.build(True)
        plan = c.info["run"].get("reservations")
        if plan:
            self.assertIn("v_n", plan["text"])
        self.execute(src, "fn_run(16,3,7);", "stack capacity")

    def test_simple_reserves_once(self):
        c = Compiler(test_ranges01.SAMPLE, opt_ranges=True)
        fast = c.build(True).split("size_t fn_weighted(")[1]
        self.assertEqual(c.info["weighted"]["reservations"], {"data": "v_count"})
        self.assertEqual(fast.count("stack->top"), 1)
        self.assertLess(fast.index("stack->top"), fast.index("for(;;)"))

    def test_renamed_and_different_shape(self):
        src = (
            LINES.replace("text", "payload")
            .replace("w:", "length:")
            .replace("w + ", "length + ")
            .replace("j < 8", "j < 5")
            .replace("% 4", "% 7")
        )
        c = Compiler(src, opt_ranges=True)
        c.build(True)
        self.assertEqual(
            c.info["run"]["reservations"]["payload"], "(5 * (v_length + 6))"
        )
        self.execute(src, "assert(fn_run(123,7,85)==slow_run(123,7,85));")

    def test_return_len_with_computed_bound(self):
        src = """fn fill(n: usize) -> usize {
    var a = Array<usize>()
    var i: usize = 0
    while i < n + 4 {
        a.push(i)
        i = i + 1
    }
    return a.len
}"""
        c = Compiler(src, opt_ranges=True)
        c.build(True)
        self.assertEqual(c.info["fill"]["reservations"], {"a": "(v_n + 4)"})
        self.execute(src, "assert(fn_fill(508)==512);")
        self.execute(src, "fn_fill(509);", "stack capacity")
        self.execute(src, "fn_fill(SIZE_MAX);", "overflow")
