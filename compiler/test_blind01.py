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
