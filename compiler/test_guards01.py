"""Call guard experiment, independent of the compiler CLI."""
import unittest

from impact.guards.extract import extract
from trials.rare.play import bodies
from trials.tasks import render


def case(tail, link="return unit(x)", **more):
    def source(n):
        return render(dict(unit=f"return x % {n}", link=link, legacy=tail, **more))
    return extract(source(5), source(6), "legacy", "unit")


class Guards(unittest.TestCase):
    def test_reef(self):
        plan = extract(render(bodies("reef", False)), render(bodies("reef")), "legacy", "unit")
        self.assertFalse(plan.reaches(318))
        self.assertTrue(plan.reaches(830))
        self.assertEqual(plan.summary()["routes"][0]["path"], ["legacy", "link", "unit"])

    def test_alias_else(self):
        plan = case("let t = x % 9\nif t == 2 || t == 1 { return 3 } else { return link(x) }")
        self.assertEqual([plan.reaches(i) for i in range(4)], [True, False, False, True])

    def test_fallthrough(self):
        plan = case("if x < 5 { if x == 1 { return 1 } }\nreturn link(x)")
        self.assertEqual([plan.reaches(i) for i in (0, 1, 5, 2**64-1)], [True, False, True, True])

    def test_partial_paths(self):
        for body in ["return link(x % 3)", "return link(x) + link(x)",
                     "if x == 1 { return link(x) }\nreturn link(x / 2)",
                     "if x == 0 || link(x) == 1 { return 2 }\nreturn 0",
                     "let a = x + 1\nreturn link(x)",
                     "if x / x == 1 { return link(x) }\nreturn 0",
                     "var y = x\nreturn link(y)"]:
            with self.subTest(body=body):
                plan = case(body)
                self.assertEqual(plan.summary()["status"], "unknown")
                self.assertNotIn("routes", plan.summary())
                with self.assertRaises(ValueError):
                    plan.reaches(0)

    def test_unrelated_and_invalid(self):
        self.assertFalse(case("return 3").reaches(0))
        self.assertTrue(case("return link(x)").reaches(0))
        self.assertEqual(extract("fn", "fn", "a", "b").summary()["status"], "unknown")
        base = render(dict(a="return b(x)", b="return 0"))
        both = render(dict(a="return b(x) + 1", b="return 1"))
        self.assertEqual(extract(base, both, "a", "b").summary()["status"], "unknown")

    def test_limit_and_signature(self):
        plan = case("if x < 8 { }\n" * 10 + "return link(x)")
        self.assertIn("budget", plan.reason)
        self.assertTrue(case("return link(x)", "return legacy(x)").reason)
        self.assertTrue(case("return link(x)", "return unit(x) + unit(x)").reason)
        a = "fn changed(y: usize) -> usize { return y }\nfn out(z: usize) -> usize { return changed(z) }"
        self.assertTrue(extract(a, a, "out", "changed").reaches(2**64-1))
        self.assertTrue(extract(a, a, "out", "absent").reason)

    def test_multiple_and_impossible(self):
        result = case("if x % 2 == 0 { return unit(x) }\nreturn link(x)",
                      "if x % 4 == 1 { return unit(x) }\nreturn 2")
        self.assertEqual(len(result.routes), 2)
        self.assertEqual([result.reaches(i) for i in range(4)], [True, True, True, False])
        never = case("if x < 5 { return link(x) }\nreturn 1",
                     "if x >= 5 { return unit(x) }\nreturn 0")
        self.assertFalse(any(never.reaches(i) for i in range(16)))

    def test_domain_and_selection(self):
        from impact.guards.study import select
        p = case("if x < 128 { return 7 }\nreturn link(x)")
        self.assertEqual(select({7, 9, 130, 195}), [7, 9, 130])
        self.assertEqual(select({7, 9, 130, 195}, p), [130, 195, 7])
        self.assertEqual(select(set(), p), [0, 1, 2])
        for x in (-1, 2**64, False):
            with self.assertRaises(ValueError):
                p.reaches(x)

    def test_counted_reef(self):
        from impact.guards.study import execute, sources
        old, new, entry, target = sources("reef")
        a, b = [execute(src, entry, target, True) for src in (old, new)]
        self.assertEqual((a[318], b[318]), ((0, 3, 0), (1, 3, 0)))
        self.assertEqual((a[830], b[830]), ((0, 7, 1), (1, 8, 1)))
