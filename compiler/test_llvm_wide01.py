"""Cross the wide-loop comparisons with the exact D104 thresholds."""

import unittest
from itertools import product

from versus_c.llvm01 import wide_cases as w

KEYS = list(
    product(
        ("low", "half", "high"),
        ("gcc", "clang"),
        (f"{n}-{k}" for n in (31, 4096, 131071) for k in range(3)),
    )
)


class Wide(unittest.TestCase):
    def test_instrument_only_driver_target(self):
        from versus_c.llvm01.varied_cases import sanitize_ir

        helper = "define i64 @fn_work_other(i64 %arg0) {\n"
        work = "define i64 @fn_work(ptr %arg0) align 32 {\n"
        text = helper + work + "define i64 @fn_last(i64 %arg0) {\n"
        self.assertEqual(
            sanitize_ir(text), text.replace("32 {", "32 sanitize_address {")
        )
        for bad in (helper, work + work):
            with self.assertRaises(ValueError):
                sanitize_ir(bad)

    def test_grid(self):
        for neighbors, count in ((False, 64), (True, 34)):
            modes = (*w.CONTROLS, *(w.MODULES if neighbors else ("solo",)))
            labels = {f"{m}{g}" for m in modes for g in w.variants(m, neighbors)}
            checks = list(w.pairs(neighbors))
            self.assertEqual(len(checks), count)
            self.assertEqual(len(set(checks)), count)
            self.assertEqual({x for pair in checks for x in pair}, labels)
            for m, gap, peer in w.positions(neighbors):
                b = f"{m}{gap}"
                for j in (0, 16, 32, 48):
                    self.assertIn((f"c{j}", b), checks)
                for mode in w.CONTROLS[1:]:
                    self.assertIn((f"{mode}{peer}", b), checks)
                self.assertIn(("solo0", b), checks)

    def test_address(self):
        ref = dict(entry="6272", loop_offset="256", hot="original")
        row = dict(gap=64, actual=64, entry=6336, loop=6592, hot="original")
        w.check_placement(row, ref)
        for k, v in (("loop", 6528), ("entry", 6272), ("actual", 0), ("hot", "other")):
            with self.assertRaises(AssertionError):
                w.check_placement({**row, k: v}, ref)
        with self.assertRaises(AssertionError):
            w.check_placement(dict(row, loop=6593), dict(ref, loop_offset=257))

    def test_repeated_outlier(self):
        scores = dict.fromkeys(KEYS, (1.0,) * 5)
        scores[KEYS[0]] = (1.12,) * 5
        scores[KEYS[9]] = (1.13,) * 5
        self.assertEqual(w.compare(scores), (52, [("low", "31-0")], False))
        scores[KEYS[9]] = (1.13, 1.04, 1.05, 1, 1.01)
        self.assertEqual(w.compare(scores), (52, [], True))
        scores[KEYS[2]] = (0.88,) * 5
        self.assertEqual(w.compare(scores), (51, [], False))

    def test_quad_thresholds(self):
        data = {m: dict.fromkeys(KEYS, 0.9) for m in w.CONTROLS}
        data["quad"] = dict.fromkeys(KEYS, 1)
        data["quad"][KEYS[-1]] = 1.25
        self.assertEqual(w.gate(data, 32768), (18, 54, []))
        data["quad"] = dict.fromkeys(KEYS, 1.01)
        data["quad"][KEYS[-1]] = 1.26
        self.assertEqual(w.gate(data, 1)[-1], ["median quad", "max quad"])


class Rising(unittest.TestCase):
    def test_signed_and_equal(self):
        from array import array
        from versus_c.llvm01 import rise_cases as rise

        words = rise.vc
        values = (words.HIGH, words.LOW, -1, 0, 0, words.HIGH, words.LOW)
        rows = array("Q", [words.word(i, v) for i, v in enumerate(values)])
        result = rise.model(rows)
        self.assertEqual(list(result), [3, rows[1], rows[2], rows[4], *rows[3:]])
        for tiny in (rows[:0], rows[:1]):
            self.assertEqual(list(rise.model(tiny)), [0, *tiny])

    def test_counts_and_implementations(self):
        from versus_c.llvm01 import rise_cases as rise

        for fraction in (1, 4, 7):
            cases = list(rise.inputs(257, fraction))
            self.assertEqual(len(cases), 3)
            for _, rows, out in cases:
                self.assertEqual(out[0], 32 * fraction)
                self.assertEqual(out[1 + out[0] :], rows[out[0] :])
        for mode in ("c", "cpp", "skip", "rust", "goose", "llvm"):
            self.assertNotEqual(rise.source(mode), rise.vc.source("adjacent", mode))
        self.assertNotEqual(rise.driver(), rise.vc.driver("adjacent"))
