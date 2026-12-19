"""Audit the P3 matched pair experiment without a tokenizer or external compilers."""

from collections import Counter
import unittest

from trials.pick.measure import schedule
from trials.weave.case import DATA, SEATS, METHODS, LIMIT, SPECIAL, parse
from trials.weave.measure import SEED, final_programs, outcomes, win
from trials.weave.oracle import controls, grade
from trials.weave.play import answer, submitted
from trials.weave.score import quiz, sessions, tables
from trials.weave.seal import search


class Weave(unittest.TestCase):
    def test_assignment(self):
        logs, seal = sessions()
        self.assertEqual(len(logs), 16)
        for block in range(4):
            group = [(order, arm) for i, order, arm in SEATS.values() if i == block]
            self.assertEqual({arm for _, arm in group}, set(METHODS))
            self.assertEqual({order for order, _ in group}, {"BA" if block % 2 else "AB"})
        for m, costs in seal["costs"].items():
            for form in ("plain", "mixed"):
                c = costs[form]
                self.assertEqual(search(m, form)["extra"], c["extra"])
                self.assertEqual(c["extra"] == 0, form == "plain")
                self.assertLessEqual(c["find"] + c["read"], LIMIT)
                self.assertLessEqual(costs["fold"] + c["special"], LIMIT)
                self.assertGreater(c["whole"], LIMIT)

    def test_budget(self):
        log = [dict(status="start", charges={"A": LIMIT, "B": 0})]
        self.assertEqual(answer("A", log, ["read", "A", "area"], len)[0], "denied")
        self.assertEqual(answer("A", log, ["find", "A", "relay"], len)[0], "denied")
        self.assertEqual(answer("A", log, ["read", "B", "paid"], len)[0], "read")
        self.assertEqual(answer("A", log, ["final", "same", "same"], len)[0], "denied")
        self.assertEqual(submitted("BA", log, "final"), {})
        log.extend(
            [
                dict(status="first", args=["first", "x", "y"]),
                dict(status="final", args=["final", "same", "z", "quiz"]),
            ]
        )
        self.assertEqual(submitted("BA", log, "final"), dict(A="z", B="x"))
        with self.assertRaises(ValueError):
            answer("A", log, ["read", "A", "risk"], len)

    def test_answers(self):
        for m in DATA:
            k = SPECIAL[m][2]
            self.assertEqual(quiz(m, k + ":4096"), (1, 1))
            self.assertEqual(quiz(m, k + ":4095"), (1, 0))
            self.assertEqual(quiz(m, "x:4096"), (0, 1))
            self.assertEqual(quiz(m, ""), (0, 0))

    def test_private_grades(self):
        controls()
        for code in ("", "x // test", "1\n", "01", "10000", "rule(x)", "x" * 121):
            with self.assertRaises(ValueError):
                parse("A", code)
        self.assertEqual(grade("A", "mixed", "(x")[0], "build")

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

    def test_interaction(self):
        rows = [
            dict(arm=k, per=v, qualified=6, correct=7) for k, v in zip(METHODS, (100, 90, 200, 179))
        ]
        self.assertTrue(win(rows))
        for change in (dict(per=None), dict(per=180), dict(correct=6), dict(qualified=5)):
            self.assertFalse(win(rows[:-1] + [dict(rows[-1], **change)]))
