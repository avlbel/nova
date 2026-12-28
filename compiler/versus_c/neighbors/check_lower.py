"""Small regressions for recognition. No user-code execution or external compiler."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ir01 import optimize
from trials.bundle.cases import correct
import lower


class NeighborProof(unittest.TestCase):
    def test_sites(self):
        for task in "ER":
            for text in correct(task):
                opt = optimize(text, compact=True, library=True)[0]
                trace, = opt.trace.values()
                self.assertEqual(trace["index_checks_removed"], 3 if task == "E" else 2)
                self.assertEqual(trace["overflow_checks_removed"], int(task == "E"))
                for mode in lower.MODES:
                    unit, trace = lower.generate(text, mode)
                    info, = trace.values()
                    self.assertTrue(info["applied"], info)
                    self.assertEqual(len(info["sites"]), 1 if task == "E" else 2)
                    self.assertNotIn("check(", unit.split("size_t fn_")[-1])
                    self.assertEqual("uintptr_t nova_a" in unit, task == "E" and mode == "reload")

    def test_independent_functions(self):
        left = correct("R")[1].replace("cur", "unused")
        right = correct("E")[1].replace("i + 1", "i + 2")
        for mode in lower.MODES:
            unit, decisions = lower.generate(left+right, mode)
            self.assertTrue(decisions["run1"]["applied"])
            self.assertFalse(decisions["edge1"]["applied"])
            self.assertIn("overflow", unit.split("size_t fn_edge1")[-1])

    def test_guards(self):
        text = correct("R")[0]
        for expr, reason in (("i < xs.len", "one bound"),
                             ("i < dst.len && i < dst.len", "no source"),
                             ("i < xs.len && i <= dst.len", "inclusive")):
            code = text.replace("i < xs.len && i < dst.len", expr)
            base = optimize(code, compact=True, library=True)[0].build(True)
            for mode in lower.MODES:
                unit, decisions = lower.generate(code, mode)
                self.assertFalse(decisions["run0"]["applied"], reason)
                self.assertEqual(unit, base)

    def test_wrong_mode(self):
        with self.assertRaises(ValueError):
            lower.generate("", "unverified")


if __name__ == "__main__":
    unittest.main()
