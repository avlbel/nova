"""Source and scheduling checks for the wide record study."""
from collections import Counter
import unittest

from versus_c.wide.measure import source, packed, keys, W, ROUNDS, comparisons, plan, driver


class WideTests(unittest.TestCase):
    def test_packed(self):
        for width in W:
            a = packed([0, 999, 1000, 2**64-1], width)
            self.assertEqual(list(a[::width]), [0, 999, 1000, 2**64-1])
            self.assertGreater(len(set(a[1::width])), 1)
            self.assertEqual(len(a), 4*width)
            text = driver(width)
            self.assertIn(f"data)[{width}]", text)
            self.assertIn("memcmp", text)

    def test_sources(self):
        for width in W:
            self.assertIn("let row = events[i]", source(width, "nova"))
            self.assertIn("events[i].key", source(width, "field"))
            self.assertEqual(source(width, "tag"), source(width, "tip"))
            self.assertIn("count(events)", source(width, "tip"))
            self.assertNotIn("count(events)", source(width, "manual"))
            self.assertEqual(source(width, "c"), source(width, "cpp"))
        a, b = keys(31)
        self.assertCountEqual(a, b)
        self.assertEqual(b, sorted(a, key=lambda x: x >= 1000))

    def test_balanced(self):
        pairs = comparisons()
        self.assertEqual(len(set(pairs)), 54)
        self.assertEqual(Counter((pair, f) for i, j, pair, f in plan()),
                         Counter({(pair, f): ROUNDS//2 for pair in pairs for f in (0, 1)}))

    def test_isolated_bound(self):
        from versus_c.wide.measure import BOUND, checked_bound
        from versus_c.bounds.proof import generate
        from ir01 import optimize
        self.assertEqual(len(comparisons(BOUND)), 36)
        self.assertEqual(Counter((pair, f) for i, j, pair, f in plan(BOUND)),
                         Counter({(pair, f): 16 for pair in comparisons(BOUND) for f in (0, 1)}))
        for w in W:
            text = source(w, "nova")
            self.assertEqual(text, source(w, "bound"))
            self.assertEqual(text, source(w, "ir"))
            self.assertEqual(generate(text)[0], checked_bound(text))
            for bad in (text.replace("total: usize = 0", "total: usize = 1"),
                        text.replace("total = total + 1", "total = total + 1\n total = total + 1")):
                self.assertEqual(generate(bad), (optimize(bad)[0].build(True), []))
                with self.assertRaises(AssertionError):
                    checked_bound(bad)

    def test_vector_controls(self):
        from versus_c.wide.vector import SERIES
        self.assertEqual(len(comparisons(SERIES)), 18)
        self.assertEqual(Counter((pair, f) for i, j, pair, f in plan(SERIES)),
                         Counter({(pair, f): 16 for pair in comparisons(SERIES) for f in (0, 1)}))
        for w in W:
            self.assertEqual(source(w, "bound"), source(w, "scalar"))
