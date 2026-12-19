"""Participant terminal boundaries, manifests, hidden regression and native linkage."""

from collections import Counter
import unittest

from trials.hints.case import ARMS, DATA, SEATS, CLIENTS, lookup, module
from trials.hints.play import answer, current, submitted


class HintTests(unittest.TestCase):
    def test_assignment(self):
        for block in range(8):
            rows = [v for v in SEATS.values() if v[0] == block]
            self.assertCountEqual([v[2] for v in rows], ARMS)
            self.assertEqual(len({v[1] for v in rows}), 1)
        self.assertEqual(Counter(v[1] for v in SEATS.values()), {"AB": 12, "BA": 12})
        for m in DATA:
            for bad in ("", "x\n", "x//1", "x /* x", "000", "100000", "return 2", "x}"):
                with self.assertRaises(ValueError):
                    module(m, bad)
            self.assertIn("fn ", lookup(m, "read", list(CLIENTS[m])))

    def test_only_own_first_attempt(self):
        for s in ("A", "B", "C"):
            arm = SEATS[s][-1]
            log = []

            def run(args):
                status, text, n, feedback = answer(s, log, args, len)
                log.append(
                    dict(
                        status=status,
                        args=args,
                        module=current(s, log),
                        charge=n,
                        feedback=feedback,
                    )
                )
                return status, text, feedback

            self.assertEqual(run(["start"])[0], "start")
            self.assertEqual(run(["why"])[0], "denied")
            self.assertEqual(run(["final", "same", "?"])[0], "denied")
            self.assertEqual(run(["read", *CLIENTS["A"], *CLIENTS["A"]])[0], "denied")
            first = run(["first", "16384 + x / 64 * 64"])
            self.assertEqual(first[2] > 0, arm == "auto")
            self.assertEqual(run(["first", "other"])[0], "denied")
            self.assertEqual(run(["why"])[0], "why" if arm == "ask" else "denied")
            self.assertEqual(run(["why"])[0], "denied")
            self.assertEqual(run(["final", "same", "unknown"])[0], "final")
            self.assertEqual(current(s, log), "B")
            self.assertEqual(submitted("A", log, "final"), "16384 + x / 64 * 64")
            self.assertIsNone(submitted("B", log, "first"))
            self.assertEqual(run(["why"])[0], "denied")
