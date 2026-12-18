"""Direct orders use source information only and keep every input."""
import unittest

from impact.direct.study import orders
from impact.guards.study import DOMAIN
from impact.mixture.cases import corpus
from impact.paths import cases as paths
from impact.reuse.plan import analyze
from impact.reuse import cases
from impact.staged import cases as staged
from trials.tasks import render


class DirectTests(unittest.TestCase):
    def test_prefix(self):
        plan = analyze(*paths.sources("double"))
        choices = orders(plan)
        self.assertEqual(choices["scan"][:3], [0, 1, 2])
        for method in ("first", "spread"):
            self.assertEqual(choices[method][:3], [463, 926, 927])

    def test_no_pruning(self):
        plan = analyze(*cases.sources("outside"))
        choices = orders(plan)
        for xs in choices.values():
            self.assertEqual(sorted(xs), list(DOMAIN))
        self.assertEqual(choices["spread"][:3], [97, 225, 353])
        noisy = orders(analyze(*staged.sources("outside")))
        self.assertEqual(noisy["spread"][:3], [50, 51, 52])
        self.assertEqual(noisy["spread"][35], 100)

    def test_fresh_candidates_before_repeats(self):
        def source(v):
            return render(dict(core=f"if x == 9 || x == 23 {{ return {v} }}\nreturn x",
                               output="let a = core(x / 4)\nreturn a + core(x / 8)"))
        plan = analyze(source(1), source(2), "output", "core")
        choices = orders(plan)
        self.assertEqual(choices["first"][:3], [36, 37, 38])
        self.assertEqual(choices["spread"][:3], [36, 92, 72])

    def test_empty_and_unknown(self):
        s, _, entry, t = paths.sources("double")
        p = analyze(s, s, entry, t)
        self.assertTrue(all(xs == list(DOMAIN) for xs in orders(p).values()))
        with self.assertRaises(ValueError):
            orders(analyze(*paths.sources("branch")))

    def test_all_forms(self):
        for case in list(corpus())[::127]:
            p = analyze(*case.sources())
            for xs in orders(p).values():
                self.assertEqual(sorted(xs), list(DOMAIN))
