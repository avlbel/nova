"""Conservative path intersections for argument ranking."""
import unittest

from impact.delta.conditions import compare
from trials.tasks import render


def pair(old, new):
    return compare(render(dict(item=old)), render(dict(item=new)), "item")


class DeltaTests(unittest.TestCase):
    def test_insert_and_remove(self):
        old = "return x % 32"
        new = "if x % 256 == 173 { return x % 32 + 8 }\n" + old
        for changes in (pair(old, new), pair(new, old)):
            self.assertFalse(changes.reason)
            self.assertEqual([x for x in range(512) if changes.matches(x)], [173, 429])

    def test_only_overlap_with_different_returns(self):
        body = "if x < %d { return 7 }\nreturn 3"
        changes = pair(body % 71, body % 75)
        self.assertEqual([x for x in range(128) if changes.matches(x)], list(range(71, 75)))

    def test_alias_and_return_after_branch(self):
        a = "let part = x % 16\nif part < 4 { if x > 12 { return part } }\nreturn 0"
        b = a.replace("return part", "return 7")
        self.assertEqual([x for x in range(24) if pair(a, b).matches(x)], [16, 17, 18, 19])
        self.assertFalse(pair(a, a.replace("part", "other")).matches(17))

    def test_coordinates_and_zero(self):
        for expr, candidate in [("x / 7", False), ("7 / x", True), ("0 - x", True),
                                ("x + 1", True), ("(1 / x) % 4", True)]:
            p = pair("return "+expr, "\nreturn "+expr)
            self.assertEqual(p.matches(0), candidate)
            self.assertEqual(p.matches(2**64-1), candidate)
        for x in (-1, 2**64, False):
            with self.assertRaises(ValueError):
                p.matches(x)

    def test_reject_incomplete_facts(self):
        for body in ["var a = x\nreturn a", "let a: int[0..7] = x\nreturn a",
                     "if x / x == 1 { return 1 }\nreturn x", "return item(x)",
                     "if x < 5 { }\n"*10 + "return x", "return ?", "return x + item(x)"]:
            p = pair("return x", body)
            self.assertTrue(p.reason, body)
            self.assertNotIn("regions", p.summary())
            with self.assertRaises(ValueError):
                p.matches(0)
