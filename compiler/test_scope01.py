"""Bounds, audit and native thresholds for P3 with competing evidence costs."""

from collections import Counter
import unittest

from trials.pick.measure import schedule
from trials.scope.case import DATA, SEATS, METHODS, LIMIT, SPECIAL, branches, parse
from trials.scope.measure import SEED, final_programs, outcomes, win
from trials.scope.oracle import CASES, compatible, fixed, grade
from trials.scope.play import answer, submitted
from trials.scope.score import quiz, sessions, tables


class Scope(unittest.TestCase):
    def test_assignment(self):
        logs, seal = sessions()
        self.assertEqual(len(logs), 18)
        for block in range(6):
            group = [(order, arm) for i, order, arm in SEATS.values() if i == block]
            self.assertEqual({arm for _, arm in group}, set(METHODS))
            self.assertEqual(len({order for order, _ in group}), 1)
        self.assertEqual(len({order for _, order, _ in SEATS.values()}), 6)
        for m, costs in seal["costs"].items():
            self.assertLess(costs["fold"], costs["full"])
            self.assertGreater(costs["ordinary"], LIMIT)
            self.assertLessEqual(costs["full"] + costs["search"] + costs["special"], LIMIT)
            self.assertEqual(len(set(SPECIAL[m])), 4)

    def test_budget(self):
        s = "A"
        log = [dict(status="start", charges={"P": LIMIT, "T": 0})]
        self.assertEqual(answer(s, log, ["read", "P", "gate"], len)[0], "denied")
        self.assertEqual(answer(s, log, ["find", "P", "gate"], len)[0], "denied")
        self.assertEqual(answer(s, log, ["read", "T", "cart"], len)[0], "read")
        self.assertEqual(answer(s, log, ["read", "T", "unknown"], len)[0], "denied")
        self.assertEqual(answer(s, log, ["final", "same", "same", "same"], len)[0], "denied")
        self.assertEqual(submitted("PTD", log, "final"), {})
        log.extend(
            [
                dict(status="first", args=["first", "a", "b", "c"]),
                dict(status="final", args=["final", "same", "x", "same", "evidence"]),
            ]
        )
        self.assertEqual(submitted("PTD", log, "final"), dict(P="a", T="x", D="c"))
        with self.assertRaises(ValueError):
            answer(s, log, ["find", "P", "r"], len)

    def test_answers(self):
        self.assertEqual(quiz("T", "sale:2048:fee,fare"), (1, 1, 1))
        self.assertEqual(quiz("T", "sale:2047:fee,fare"), (1, 0, 1))
        self.assertEqual(quiz("T", "cart:2048:fee,fare,fee"), (0, 1, 0))
        self.assertEqual(quiz("T", ""), (0, 0, 0))

    def test_private_grades(self):
        for m in DATA:
            for i in (0, 1):
                self.assertEqual(compatible(m, i), [CASES[m][i + 4]])
            self.assertEqual(grade(m, fixed(m))[0], "ok")
            self.assertEqual(grade(m, branches(m))[1], 2)
            draft = grade(m, branches(m, True))
            self.assertEqual(draft[1], 0)
            self.assertGreater(min(draft[2:5]), 0)
        self.assertEqual(grade("T", fixed("T", values=(69, 91))), ("wrong", 0, 1, 0, 1, 0))
        self.assertEqual(grade("P", fixed("P", values=(82, 48))), ("wrong", 0, 0, 3, 0, 0))
        self.assertEqual(grade("D", fixed("D") + "|" + fixed("D").split("|")[0])[-1], 1)
        for code in (
            "",
            "if x == 917 { return 97 }",
            "if x == 198 { return 7 }",
            fixed("P") + "\n",
        ):
            with self.assertRaises(ValueError):
                parse("P", code)

    def test_paired_eligibility(self):
        costs, _ = tables()
        apps, owners = final_programs()
        frequencies = Counter((r["name"], r["order"], r["flip"]) for r in schedule(apps, SEED))
        self.assertEqual(len(frequencies), 4 * len(apps))
        self.assertEqual(set(frequencies.values()), {15})
        none = outcomes(costs, {}, {})
        self.assertTrue(all(r["per"] is None for r in none))
        self.assertFalse(win(none))
        good = {name: {"random": (1.1, 32768), "grouped": (1.1, 32768)} for name in apps}
        full = outcomes(costs, owners, good)
        self.assertEqual(sum(r["qualified"] for r in full), len(owners))
        failing = next(iter(owners.values()))
        good[failing]["grouped"] = (1.11, 100)
        partial = outcomes(costs, owners, good)
        self.assertLess(sum(r["qualified"] for r in partial), len(owners))
        self.assertEqual(outcomes(costs, owners, good, 1.25), full)
        good[failing]["grouped"] = (1.0, 32769)
        self.assertEqual(outcomes(costs, owners, good), partial)
        self.assertEqual([r["total"] for r in none], [r["total"] for r in partial])

    def test_search_is_a_real_control(self):
        from trials.scope.cost import evidence

        logs, _ = sessions()
        counted = evidence(
            "P",
            [
                dict(status="find", args=["find", "P", "tick"]),
                dict(status="read", args=["read", "P", *SPECIAL["P"]]),
                dict(status="first"),
                dict(status="read", args=["read", "P", "pier"]),
            ],
        )
        self.assertEqual(counted, dict(complete=1, ordinary=0, queries=1, exact=1))
        for seat, log in logs.items():
            first = next(i for i, e in enumerate(log) if e["status"] == "first")
            for m in DATA:
                self.assertEqual(evidence(m, log), evidence(m, log[:first]))

    def test_overhead(self):
        from trials.scope.cost import crossing

        self.assertEqual(crossing({"tests": (100, 10, 1), "fold": (260, 14, 2)}), 10)
        self.assertIsNone(crossing({"tests": (100, 10, 0), "fold": (260, 14, 2)}))
        self.assertIsNone(crossing({"tests": (100, 10, 1), "fold": (260, 20, 2)}))
        self.assertIsNone(crossing({"tests": (100, 10, 1), "fold": (260, 22, 2)}))
