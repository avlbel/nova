"""An external array never acquires an implicit content contract."""

import unittest
from nova01 import Compiler
from versus_c.call_range.raw import automatic, first, source, widest, vectors, HAND, last
from random import Random


class RawTests(unittest.TestCase):
    def test_mask_requires_proof_for_every_word_in_group(self):
        for m, expr in first().items():
            comp = Compiler(source(expr))
            comp.build(True)
            mask, proof = widest(comp.fns["rule"])
            self.assertEqual(mask, 2 ** HAND[m][-1] - 1)
            self.assertLess(proof.result[1], 2**32)
            for x in (0, 1, mask - 1, mask, mask + 1, last(m)):
                for y in (0, mask, mask + 1, last(m)):
                    self.assertEqual((x | y) <= mask, x <= mask and y <= mask)
            for mode in ("whole", "block"):
                code = automatic(expr, mode)
                self.assertIn(f"flags<=UINT32_C({mask})", code)
                self.assertIn("if (cap<n)", code)
                self.assertIn("slow(count,a+start,count,dst)", code)

    def test_fallback(self):
        for expr in ("x - 1", "3 / x", "x % (x % 513)", "x * 99999 * 99999"):
            base = automatic(expr, "base")
            self.assertEqual(automatic(expr, "whole"), base)
            self.assertEqual(automatic(expr, "block"), base)
        for text in ("x\n}", "x; return 0", "read(x)", "x // 5"):
            with self.assertRaises(ValueError):
                automatic(text, "block")

    def test_distribution(self):
        for m in "ABC":
            mask = 2 ** HAND[m][-1] - 1
            cases = vectors(Random(54), m, mask)
            self.assertEqual(
                [sum(x > mask for x in xs) for xs in cases.values()], [0, 8, 4096, 4096, 32768]
            )
            self.assertCountEqual(cases["packed"], cases["spaced"])
            self.assertTrue(all(max(xs) <= last(m) for xs in cases.values()))

    def test_rounding_can_fail_before_representable_output(self):
        from versus_c.call_range.raw import expected
        from versus_c.call_range.raw_checks import checked_result

        for top in (2**32 - 1, 2**64 - 1):
            self.assertLessEqual(expected("C", top - 22), top)
            self.assertIsNone(checked_result("C", top - 22, top))
            self.assertEqual(checked_result("C", top - 23, top), top - 15)

    def test_pause_fallback_and_adverse_inputs(self):
        from versus_c.call_range.adapt import Adaptive, inputs

        self.assertEqual(Adaptive("1 / x").generate(), automatic("1 / x", "base"))
        mask = 2**31 - 1
        data = inputs(Random(42), "C", mask)
        self.assertEqual(sum(v > mask for v in data["random"]), 8)
        xs = data["bursts"]
        self.assertEqual(
            [sum(v > mask for v in xs[i : i + 256]) for i in range(0, len(xs), 256)],
            [int(k % 10 < 2) for k in range(128)],
        )
