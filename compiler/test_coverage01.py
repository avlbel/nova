"""Finite postconditions for the weave modules and the independent B4 replay."""
import copy
import unittest

from trials.coverage import bridge, b4
from impact.returns.effects import Trap


class Coverage(unittest.TestCase):
    def test_plans(self):
        for m in "AB":
            for audit, count, size in [(False, 27, 106561), (True, 28, 114752)]:
                jobs = b4.jobs(m, audit)
                self.assertEqual(len(jobs), count)
                self.assertEqual(sum(len(j.domain) for j in jobs), size)
                self.assertEqual(next(j.domain.stop for j in jobs if j.entry == bridge.case.SPECIAL[m][1]), 8192)
                self.assertEqual(next(j.domain.stop for j in jobs if j.entry == bridge.GUARD), 4096)

    def test_separate_errors(self):
        table = bridge.tables()[1]
        for name, key, x in [("nonminimal", "check_band", "4095"),
                             ("late_only", "bond", "8191")]:
            raw = bridge.pair("B", "mixed", table["examples"][name]["source"])
            code, report, _ = bridge.run(raw, "B", execute=True)
            self.assertEqual(code, 1)
            bad = [j for j in report["checks"] if j["status"] == "violation"]
            self.assertEqual([j["entry"] for j in bad], [key])
            self.assertEqual(bad[0]["examples"][0]["x"], x)

    def test_incomplete_or_different(self):
        wanted = {"risk": [Trap("zero divisor", "11:8"), 9]}
        for actual in ({}, {"risk": wanted["risk"][:-1]},
                       {"risk": [Trap("zero divisor", "12:8"), 9]},
                       {"risk": [Trap("overflow", "11:8"), 9]},
                       {"risk": [wanted["risk"][0], 10]}):
            with self.assertRaises(AssertionError):
                b4.same("control", wanted, actual)

    def test_archive(self):
        rows = b4.read(b4.ARCHIVE)
        b4.verify(rows)
        faults = [rows[:-1], [*rows, rows[-1]], [rows[0], rows[2], rows[1], *rows[3:]]]
        for key in ("source", "b4", "python"):
            changed = copy.deepcopy(rows)
            changed[1][key] = "0"*64
            faults.append(changed)
        for invalid in faults:
            with self.assertRaises(AssertionError):
                b4.verify(invalid)
