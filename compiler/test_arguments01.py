"""Regression cases for forward substitution and exact, limited inverse queries."""
import unittest

from impact.guards.extract import extract
from impact.arguments.mapping import inverse, select_inputs
from trials.guards.play import bodies
from trials.tasks import render


def scenario(out, mid="return core(x)"):
    def source(n):
        return render(dict(core=f"return x % {n}", mid=mid, out=out))
    return extract(source(7), source(8), "out", "core", arguments=True)


class ArgumentTests(unittest.TestCase):
    def test_hull_and_drum(self):
        for name in ("hull", "drum"):
            pair = [render(bodies(name, new)) for new in (False, True)]
            self.assertTrue(extract(*pair, "legacy", "unit").reason)
            p = extract(*pair, "legacy", "unit", arguments=True)
            self.assertFalse(p.reason)
            if name == "hull":
                self.assertEqual(select_inputs({17}, p), [51, 52, 53])
                self.assertEqual(inverse(p, 17), dict(status="known", first=51, last=53, period=216))
                self.assertEqual(p.argument_at(267), 17)
            else:
                self.assertEqual(inverse(p, 72), {"status": "empty"})

    def test_nested_guard(self):
        p = scenario("let v = x / 3\nreturn mid(v)",
                     "if x % 2 == 0 { return core(x % 5) }\nreturn 1")
        self.assertEqual([p.argument_at(i) for i in [0, 1, 3, 5, 6, 8, 30]],
                         [0, 0, None, None, 2, 2, 0])
        self.assertEqual(inverse(p, 0)["status"], "unknown")

    def test_boundaries(self):
        maximum = 2**64 - 1
        p = scenario("return mid(x / 2)", "return core(x / 3)")
        self.assertEqual(p.argument_at(maximum), maximum // 6)
        self.assertEqual(inverse(p, maximum // 6),
                         dict(status="known", first=(maximum // 6)*6, last=maximum, period=None))
        self.assertEqual(inverse(p, maximum), {"status": "empty"})
        for value in (True, -1, 2**64):
            with self.assertRaises(ValueError):
                inverse(p, value)

    def test_inversion(self):
        for div, mod, scale in [(1, 1, 1), (2, 17, 3), (11, 5, 7), (3, 21, 4)]:
            p = scenario(f"return mid(x / {div})", f"return core((x % {mod}) / {scale})")
            for v in range(mod + 1):
                inv = inverse(p, v)
                for x in range(div * mod * 2):
                    self.assertEqual(inv["status"] == "known" and
                                     inv["first"] <= x % inv["period"] <= inv["last"],
                                     (x // div) % mod // scale == v)

    def test_refusals(self):
        for body in ["return mid(x / 0)", "return mid(x / x)", "return mid(x + 1)",
                     "return mid(x * 2)", "return mid(5)", "return mid(x) + mid(x)",
                     "if x == 0 { return mid(x) }\nreturn mid(x - 1)",
                     "let a = x / x\nlet b = x + 1\nreturn mid(x)"]:
            with self.subTest(body=body):
                p = scenario(body)
                self.assertEqual(p.summary()["status"], "unknown")
                self.assertNotIn("routes", p.summary())
                with self.assertRaises(ValueError):
                    p.argument_at(1)
                self.assertEqual(select_inputs({3, 7, 9}, p), [3, 7, 9])
        nested = scenario("return mid(x % 9)", "return core(x % 5)")
        self.assertEqual(nested.argument_at(17), 3)
        self.assertEqual(inverse(nested, 3)["status"], "unknown")

    def test_instrumented_calls(self):
        from impact.arguments.cases import sources
        from impact.guards.study import execute
        for name in ("cascade", "hull", "fork"):
            a, b, entry, target = sources(name)
            p = extract(a, b, entry, target, arguments=True)
            data = execute(b, entry, target, True, capture=True)
            for x, (_, _, hits, actual) in data.items():
                arg = p.argument_at(x)
                self.assertEqual(hits, int(arg is not None))
                if hits:
                    self.assertEqual(arg, actual)

    def test_branch_preference(self):
        p = scenario("if x < 128 { return mid(x / 4) % 4 }\nreturn mid(x / 8)",
                     "return core(x % 32)")
        self.assertEqual(select_inputs({5}, p), [20, 296, 21])
        self.assertIsNone(scenario("return x").argument_at(0))
        self.assertEqual(inverse(scenario("return x"), 0), {"status": "empty"})
