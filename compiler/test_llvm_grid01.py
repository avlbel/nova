"""Regression checks for fixed-driver address comparisons."""

import unittest
from versus_c.llvm01 import grid_cases as g, varied_cases as vc


class AddressGrid(unittest.TestCase):
    def test_equal_entries(self):
        for i in range(8):
            addr = g.address(i)
            self.assertEqual(addr, 0x18A0 + 32 * i)
            for offset in (0, 32, 64):
                gap = g.padding(i, offset)
                self.assertGreaterEqual(gap, 0)
                self.assertEqual((0x1850 + gap + 31) // 32 * 32 + offset, addr)

    def test_independent_comparisons(self):
        grid, peers = list(g.geometry()), list(g.external())
        for data, n in ((grid, 54), (peers, 92)):
            self.assertEqual(len(data), n)
            self.assertEqual(len(set(data)), n)
        for i in range(8):
            self.assertIn((f"solo{i}", f"two{i}"), grid)
            for j in (0, 16, 32, 48):
                self.assertIn((f"c{j}", f"solo{i}"), peers)
        self.assertIn(("one2", "one3"), grid)
        self.assertIn(("one1", "one7"), grid)
        self.assertNotIn(("one1", "one2"), grid)

    def test_positions_and_tail(self):
        self.assertEqual(len(g.samples(True)), 18)
        self.assertEqual(len(g.samples(False)), 16)
        for name, (x, y, reps) in g.samples(True).items():
            n = len(x)
            phase = int(name[-1])
            self.assertEqual(y, vc.model("adjacent", x))
            self.assertEqual(y[0], (n - 1) // 8)
            self.assertEqual(y[1 : y[0] + 1], x[phase : n - 1 : 8])
            self.assertEqual(reps * (n - 1), 2097152)

    def test_predeclared_limits(self):
        stable = [1.11] * 5
        flat = [1] * 5
        mixed = [1.13, 0.98, 1.10, 1.07, 1.08]
        self.assertTrue(g.phase_pass([stable] * 3 + [flat]))
        self.assertFalse(g.phase_pass([stable] * 2 + [mixed, flat]))
        self.assertFalse(g.phase_pass([[1.09] * 5] * 4))
        self.assertFalse(g.exception(stable, mixed))
        self.assertTrue(g.exception(stable, stable))
        self.assertFalse(g.exception(stable, [0.85] * 5))
        self.assertTrue(g.exception([0.89] * 5, [0.85] * 5))
