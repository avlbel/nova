"""An argument fact applies to one call and only after its operand succeeds."""

import unittest

from nova01 import Compiler, Error
from versus_c.call_range.project import ProjectCompiler, mask

BASE = """fn scale(x: usize) -> usize {
    return 17 * x + 3
}
"""


class CallRangeTests(unittest.TestCase):
    def checked(self, src):
        plain, project = Compiler(src), ProjectCompiler(src)
        plain.build(True)
        project.build(True)
        self.assertEqual(plain.info, project.info)
        return plain, project

    def test_rounding(self):
        for bad in (None, (0, 2**64 - 1), (0, 2**63), (3, 1), (-1, 4), (1, 1), (0, 0)):
            self.assertIsNone(mask(bad))
        for high, expect in [
            (1, 1),
            (7, 7),
            (8, 15),
            (9, 15),
            (28671, 32767),
            (57342, 65535),
            (2**32, 2**33 - 1),
        ]:
            self.assertEqual(mask((0, high)), expect)
            self.assertTrue(all(x & expect == x for x in (0, high // 2, high - 1, high)))

    def test_valid_record_and_open_word(self):
        src = (
            BASE
            + """struct Ticket {
    serial: int[1..1024]
}
fn bounded(t: Ticket) -> usize {
    return scale(t.serial)
}
fn external(x: usize) -> usize {
    return scale(x)
}
"""
        )
        a, b = self.checked(src)
        self.assertEqual(a.done["scale"], b.done["scale"])
        self.assertEqual(a.done["external"], b.done["external"])
        self.assertNotEqual(a.done["bounded"], b.done["bounded"])
        (use,) = b.uses
        self.assertEqual(
            (use.owner, use.target, use.interval, use.mask), ("bounded", "scale", (1, 1024), 2047)
        )
        self.assertIn("& UINT64_C(2047)", b.done["bounded"])

    def test_guard_does_not_flow_backwards(self):
        for src in (
            BASE
            + """fn use(x: usize) -> usize {
    if x < 42 { return scale(x) }
    return scale(x)
}
""",
            BASE
            + """fn use(x: usize) -> usize {
    if x >= 42 { return scale(x) } else { return scale(x) }
}
""",
        ):
            a, b = self.checked(src)
            self.assertEqual([u.interval for u in b.uses], [(0, 41)])
            self.assertEqual(b.done["use"].count("fn_scale("), 2)
            self.assertEqual(b.done["use"].count("& UINT64_C(63)"), 1)
        a, b = self.checked(
            BASE
            + """fn use(x: usize) -> usize {
    var y = x
    if y < 42 {
        y = x + 100
        return scale(y)
    }
    return scale(y)
}
"""
        )
        self.assertFalse(b.uses)
        self.assertEqual(a.done, b.done)

    def test_range_parameter_and_unsupported_shapes(self):
        src = """fn limit(x: int[0..7]) -> usize { return x }
fn pair(x: usize, y: usize) -> usize { return x + y }
fn checkit(x: usize) -> bool { return x > 2 }
fn use(x: usize) -> usize {
    if checkit(x % 4) { return pair(x % 8, x % 4) }
    return limit(x)
}
"""
        a, b = self.checked(src)
        self.assertFalse(b.uses)
        self.assertEqual(a.done, b.done)
        self.assertIn("range int[0..7]", b.done["limit"])

    def test_nested_calls_and_order(self):
        src = (
            BASE
            + """fn use(x: usize) -> usize {
    return scale(scale(3 / x) % 512)
}
"""
        )
        a, b = self.checked(src)
        self.assertCountEqual([u.interval for u in b.uses], [(0, 3), (0, 511)])
        body = b.done["use"]
        self.assertEqual(body.count("fn_scale("), 2)
        self.assertLess(body.index("zero divisor"), body.index("fn_scale("))
        self.assertEqual(a.done["scale"], b.done["scale"])

    def test_error_not_hidden(self):
        for text in (
            BASE.replace("17 * x", "x * false"),
            BASE + "fn use(x: usize) -> usize { return scale(x % 8, x) }",
        ):
            errors = []
            for compiler in (Compiler, ProjectCompiler):
                with self.assertRaises(Error) as caught:
                    compiler(text).build(True)
                errors.append(str(caught.exception))
            self.assertEqual(*errors)
