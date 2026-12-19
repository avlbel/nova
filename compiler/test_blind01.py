"""Regression checks for the masked first submission and the open API."""

from collections import Counter
import unittest

from trials.blind.case import ARMS, CLIENTS, SEATS, TASKS, card, module
from trials.blind.play import answer, feedback, submitted


class TerminalTests(unittest.TestCase):
    def test_wave_balance(self):
        self.assertEqual(len(SEATS), 72)
        for i in range(6):
            rows = [v for v in SEATS.values() if v[0] == i]
            self.assertEqual(
                Counter((m, a) for _, _, m, a in rows), Counter((m, a) for m in TASKS for a in ARMS)
            )
            for w in range(i * 4, i * 4 + 4):
                group = [v for v in rows if v[1] == w]
                self.assertEqual(len({v[2] for v in group}), 1)
                self.assertCountEqual([v[-1] for v in group], ARMS)

    def test_pre_first_is_identical(self):
        for m in TASKS:
            prefixes = set()
            replies = {}
            for s, (_, _, task, arm) in SEATS.items():
                if m != task or arm in replies:
                    continue
                log = []

                def issue(*args):
                    status, text, charge, extra = answer(s, log, list(args), len)
                    log.append(dict(status=status, args=list(args), charge=charge))
                    return status, text, charge, extra

                start = issue("start")
                self.assertEqual(start, ("start", card(m), 0, 0))
                prefixes.add((start, issue("read", next(iter(CLIENTS[m]))), issue("find", "rule")))
                self.assertEqual(issue("final", "same", "?")[0], "denied")
                self.assertEqual(issue("read", *CLIENTS[m], *CLIENTS[m])[0], "denied")
                replies[arm] = issue("first", "x + 4096")
                self.assertEqual(issue("first", "x")[0], "denied")
                self.assertEqual(issue("final", "same", "?")[0], "final")
                self.assertEqual(submitted(log, "final"), "x + 4096")
                with self.assertRaises(ValueError):
                    issue("read", "rule")
            self.assertEqual(len(prefixes), 1)
            self.assertEqual(replies["tests"][-1], 0)
            self.assertTrue(replies["example"][1].startswith(replies["tests"][1] + "\n"))
            self.assertTrue(replies["scope"][1].startswith(replies["example"][1] + "\n"))
            self.assertEqual("% " in replies["scope"][1], m != "D")

    def test_feedback_refusals(self):
        for m in TASKS:
            for expr in ("", "x\n", "x // x", "a", "/*x*/", "000", "10 ** 6" + " " * 130, "x;"):
                with self.assertRaises(ValueError):
                    module(m, expr)
            self.assertIn("недоступен", feedback(m, "x +", "scope"))
            self.assertEqual(feedback(m, "x", "tests"), "")
        self.assertIn("API открыт", feedback("D", "x + 4096", "scope"))
        self.assertIn("65536", feedback("B", "x * 37 + 9", "scope"))


class AuditTests(unittest.TestCase):
    def test_credit_is_per_seat_cost_includes_failures(self):
        from trials.blind.score import aggregate, tables

        rows, grades = tables()
        self.assertEqual(len(grades), 144)
        self.assertTrue(all(ok for _, ok in grades.values()))
        self.assertEqual(sum(int(r["commands"]) for r in rows), 291)
        self.assertEqual(len({(SEATS[s][2], expr) for (s, _), (expr, _) in grades.items()}), 9)
        for arm, result in aggregate(set(), rows=rows).items():
            self.assertIsNone(result["cost"])
            self.assertEqual(result["passed"], 0)
            seats = [r["seat"] for r in rows if r["arm"] == arm]
            ok = {(seats[0], "first"), (seats[1], "final")}
            one = aggregate(ok, rows=rows)[arm]
            self.assertEqual((one["gained"], one["lost"]), (1, 1))
            self.assertEqual(one["cost"], result["total"])
            self.assertEqual(aggregate(ok, omit=0, rows=rows)[arm]["n"], 23)
            self.assertEqual(aggregate(ok, exclude="D", rows=rows)[arm]["n"], 18)

    def test_pairing_and_family(self):
        from trials.blind.compare import pairs

        ok = {(s, "final") for s, (_, w, _, a) in SEATS.items() if w < 6 and a == "scope"}
        self.assertEqual(pairs(ok, "example", "tests")["p"], 1)
        self.assertEqual(pairs(ok, "scope", "tests")["delta"], -6)
        self.assertEqual(
            pairs(ok, "tests", "scope"),
            dict(delta=6, discordant=6, p=2 / 64, adjusted=6 / 64),
        )

    def test_joint_gate(self):
        from trials.blind.measure import ORDERS, qualifies

        edge = {k: (1.10, 32768) for k in ORDERS}
        self.assertTrue(qualifies(edge, 1.10))
        for failure in [(1.10001, 1), (0.25, 32769)]:
            self.assertFalse(qualifies({**edge, ORDERS[0]: failure}, 1.10))
        del edge[ORDERS[0]]
        self.assertFalse(qualifies(edge, 1.10))

    def test_open_error_order(self):
        from importlib.util import find_spec
        from trials.blind.oracle import mismatch

        if find_spec("z3") is None:
            self.skipTest("additional open-word oracle requires z3-solver")
        self.assertEqual(mismatch("x + 4096"), ("unsat", None))
        self.assertEqual(mismatch("(x + 4096)")[0], "sat")
        self.assertEqual(mismatch("x + 4096 + (0 / (x + 1))")[0], "unsat")
        self.assertEqual(mismatch("x + 4096 + (0 / x)"), ("sat", 0))
        self.assertEqual(mismatch("x % 32768 + 4096")[0], "sat")
