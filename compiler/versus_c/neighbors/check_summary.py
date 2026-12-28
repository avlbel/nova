"""A balanced deletion must keep a 15/15 split in the real report."""
from itertools import product
from random import Random
from statistics import median
import unittest

from summary import Panel, sensitivity, timing


class Summary(unittest.TestCase):
    def test_bounds(self):
        rng = Random(201736)
        for n in (2, 3, 5, 16):
            parts = [[timing.Pair(100, rng.randint(1, 200), 2, 3, flip)
                      for _ in range(n)] for flip in range(2)]
            pairs = parts[0] + parts[1]
            possible = [median(p.ratio for i,p in enumerate(pairs) if i not in (a,b+n))
                        for a,b in product(range(n),repeat=2)]
            self.assertEqual(sensitivity(pairs), (min(possible),max(possible)))
            rng.shuffle(pairs)
            self.assertEqual(sensitivity(pairs), (min(possible),max(possible)))

    def test_cutoffs(self):
        panel = Panel([1.10]*4, 32768, 1.05, 0.9, 1.11, False)
        self.assertTrue(panel.candidate)
        for key, value in (("noise",True), ("ratios",[1.100001]), ("peak",32769), ("vs_opt",1.050001)):
            self.assertFalse(Panel(**{**vars(panel), key:value}).candidate)


if __name__ == "__main__":
    unittest.main()
