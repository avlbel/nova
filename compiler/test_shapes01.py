"""Keep the producer and consumer factors independent at equal storage width."""

import unittest
from ir01 import optimize
from test_irreduce01 import SENSOR
from versus_c.integration.shape_source import change, FORMS


class ShapeTests(unittest.TestCase):
    def test_control(self):
        for d in (1009, 1024):
            self.assertEqual(
                change(SENSOR, "nova", d, True, False), SENSOR.replace("1009", str(d))
            )
            for value in range(d):
                self.assertEqual(value > 564, 3 * value + 7 > 1700)

    def test_inspection(self):
        for d, affine, high in FORMS:
            text = change(SENSOR, "nova", d, affine, high)
            self.assertEqual("var high" in text, high)
            self.assertEqual("3 * reading + 7" in text, affine)
            for fused in (True, False):
                compiler, _ = optimize(
                    text,
                    prove_count=True,
                    prove_sum=True,
                    stream=fused,
                    reserve=None if fused else "view",
                )
                facts = compiler.trace["calibrate"]
                self.assertEqual(facts["storage_bits"], 16)
                self.assertEqual(facts["fused"], fused)
                if not fused:
                    self.assertEqual(facts["reserve"]["snapshot"], "samples")
                self.assertEqual(len(facts["count_sites"]), 1)
                self.assertEqual(
                    [x["upper"] for x in facts["sum_bounds"]],
                    [3 * d + 4 if affine else d - 1],
                )
