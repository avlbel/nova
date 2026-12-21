import unittest

from versus_c.llvm01 import placement


class Placement(unittest.TestCase):
    def test_offsets(self):
        for gap in placement.GAPS:
            matched = placement.matching(gap)
            self.assertIn(matched, placement.GAPS)
            self.assertEqual((matched + 0x90) % 64, (gap + 0xA0) % 64)
            self.assertNotEqual(gap, matched)

    def test_balanced_pairs(self):
        pairs = list(placement.pairs())
        self.assertEqual(len(set(pairs)), 40)
        self.assertEqual(sum(a == b for a, b in pairs), 2)
        self.assertIn(("route48", "o10"), pairs)
        self.assertIn(("route48", "o148"), pairs)
