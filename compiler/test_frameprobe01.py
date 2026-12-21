"""A forwarded element only dispenses with the frame after a lane check."""

import unittest

from ir01 import optimize
from test_irreduce01 import SENSOR
from test_ircount01 import FILTER
from versus_c.integration.frame_probe import lower


class FrameProbeTests(unittest.TestCase):
    def test_candidate(self):
        for pack in (True, False):
            for mode in ("probe", "ready"):
                code, changed = lower(SENSOR, mode, pack=pack)
                self.assertEqual(changed, ["calibrate"])
                body = code.split("size_t fn_calibrate(")[-1]
                width = "Narrow16_usize" if pack else "Array_0_usize"
                self.assertEqual(body.count("open_" + width + "("), 1)
                self.assertEqual(body.count("leave_frame("), 1)
                self.assertLess(
                    body.index("forwarded;"), body.index("open_" + width + "(")
                )
                self.assertIn("nova_lane->capacity", body)
                self.assertEqual(body.count("SIZE_MAX / UINT64_C(3031)"), 2)
                self.assertIn("resize_frame(v_values.frame,", body)

    def test_refusal(self):
        for text in (
            FILTER,
            SENSOR.replace(
                "return total + alerts",
                "if alerts > 0 { return total }\n    return alerts",
            ),
            SENSOR.replace(
                "var values =", "var extra = Array<i32>()\n    var values ="
            ),
            "fn echo(a: usize) -> usize { return a }\n"
            + SENSOR.replace("return total + alerts", "return echo(total)"),
            SENSOR.replace("var values =", "var start: usize = 0\n    var values ="),
            SENSOR.replace(
                "values.push(3 * reading + 7)", "values.push(samples[i] / i)"
            ),
        ):
            ref, _ = optimize(
                text, prove_count=True, prove_sum=True, stream=True, compact=True
            )
            for mode in ("probe", "ready"):
                code, changed = lower(text, mode)
                self.assertEqual(changed, [])
                self.assertEqual(code, ref.build(True))

    def test_split_slow_body(self):
        from versus_c.integration.frame_split import split, force

        expected, _ = optimize(
            SENSOR, stream=True, prove_sum=True, prove_count=True, compact=True
        )
        reference = expected.done["calibrate"]
        code, names = split(SENSOR)
        self.assertEqual(names, ["calibrate"])
        self.assertIn(reference.replace("fn_calibrate", "nova_slow_calibrate"), code)
        hot = code.split("size_t fn_calibrate(")[1]
        self.assertNotIn("open_Narrow", hot)
        self.assertNotIn("leave_frame(", hot)
        self.assertIn("return nova_slow_calibrate(v_samples);", hot)
        self.assertIn("forwarded;", hot)
        code, names = force(SENSOR)
        self.assertEqual(names, ["calibrate"])
        self.assertEqual(
            code.replace("__attribute__((always_inline)) ", ""),
            lower(SENSOR, "probe")[0],
        )
