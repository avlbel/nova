"""Controls for the complement, the manual row layout, pair roles and hard limits."""
from collections import Counter
from itertools import product
import unittest

from miss_report import gates, trial, rt


class Miss(unittest.TestCase):
    def test_scan(self):
        for task, src in trial.trial.PROGRAMS.items():
            old, trace = trial.generate(src, "window")
            new, decision = trial.generate(src, "miss")
            self.assertEqual(trace, decision)
            trial.miss_scan.check_scan(old, new)
            for before, after in (("nv_stop-", "nv_pairs-"), ("1-nv_take", "nv_take"),
                                  ("nv_misses=0", "nv_misses=1"), ("-nv_take);", "nv_take);"),
                                  ("nv_pairs <", "nv_pairs <=")):
                with self.assertRaises((ValueError, AssertionError, IndexError)):
                    trial.miss_scan.check_scan(old, new.replace(before, after))

    def test_programs(self):
        applications = trial.sources()
        self.assertEqual(len(trial.expected(applications)), 12)
        for task in rt.TASKS:
            rows = applications[task, "record"]
            self.assertEqual(rows.count("Entry, "), len(rt.native.FIELDS[task]))
            self.assertEqual(rows.count("xs[i + 1]."), 2)
            self.assertNotIn("const int32_t *xs", rows)
            self.assertEqual(rows.count("restrict"), 2)

    def test_schedule(self):
        with trial.experiment():
            for seed in trial.SEEDS:
                got = Counter(tuple(row[k] for k in ("cc","task","order","app","ref","flip"))
                              for row in rt.schedule(seed))
                self.assertEqual(sum(got.values()), 3072)
                self.assertEqual(got, {(c,t,k,a,b,f):16 for c,t,k,(a,b),f
                                      in product(rt.CC,rt.TASKS,rt.native.ORDERS,trial.PAIRS,(0,1))})
            self.assertEqual(rt.native.REPS, 128)
            self.assertEqual(rt.native.DRIVER, trial.DRIVER)
        self.assertEqual(rt.native.REPS, 32)

    def test_thresholds(self):
        ratios = {("miss", "local"): .95, ("miss", "mask"): 1.05,
                  ("miss", "window"): 1.05, ("miss", "c"): 1.10,
                  ("miss", "record"): 1.10, ("record", "c"): .90}
        base = {("clang", "S", o, *pair): (ratios.get(pair, 1.), 300, 32768)
                for o, pair in product(rt.native.ORDERS, trial.PAIRS)}

        def evaluate(pair, value):
            changed = dict(base)
            changed[("clang", "S", "grouped", *pair)] = value
            return gates("clang", "S", (base, changed))

        result = gates("clang", "S", (base, base))
        self.assertTrue(result["passed"])
        self.assertEqual(result["record"], "faster")
        for pair, ratio in ratios.items():
            row = evaluate(pair, (ratio+1e-8, 200, 200))
            if pair[0] == "miss":
                self.assertFalse(row["passed"])
            else:
                self.assertEqual(row["record"], "small_or_mixed")
        self.assertFalse(evaluate(("miss", "miss"), (1., 700, 32769))["passed"])
        self.assertEqual(evaluate(("record", "record"), (1.051, 11, 12))["noisy"], 1)


if __name__ == "__main__":
    unittest.main()
