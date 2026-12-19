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

    def test_hot_scope_is_not_all_clients(self):
        from trials.hints.oracle import grade, COLD, FIXED, WIDE
        from trials.hints.play import public, hint

        self.assertEqual(public("B", COLD), "ok")
        self.assertEqual(grade("B", COLD), ("wrong", 0, 12288, 12288, 0))
        self.assertIn("4095", hint("B", WIDE["B"]))
        self.assertIn("Вне", hint("B", WIDE["B"]))
        for m in DATA:
            for expr in (FIXED[m], WIDE[m]):
                self.assertEqual(grade(m, expr)[0], "ok")

    def test_experimental_gates(self):
        from trials.hints import oracle
        from trials.hints.measure import HERE, admission, build_suite, metrics, accepted
        from trials.hints.score import tables, outcomes

        gate, _ = build_suite(oracle, admit=True)
        self.assertTrue(admission(gate, HERE / "admission", False))
        study, owners = build_suite(oracle)
        stats = metrics(study, HERE / "native", False)
        costs, grades = tables()
        self.assertEqual(
            set(owners), {(s, m) for (s, m, k), (_, ok) in grades.items() if k == "final" and ok}
        )
        self.assertTrue(all(r["cost"] is None for r in outcomes(set())))
        rows = list(outcomes(accepted(owners, stats, "gcc")))
        self.assertEqual(sum(r["n"] for r in rows), 48)
        self.assertEqual(sum(r["total"] for r in rows), sum(int(c["total"]) for c in costs))

    def test_fresh_inputs_and_exact_block_comparison(self):
        from trials.hints.followup import paired, replicate, waves, transition, DATA, HERE
        from trials.hints.measure import build_suite
        from trials.hints import oracle

        result, owners = replicate()
        initial, _ = build_suite(oracle)
        self.assertNotEqual(list(result.inputs()), list(initial.inputs()))
        self.assertEqual(len(result.replay(HERE / "replicate")), 84)
        self.assertEqual(len(owners), 96)
        ok = {(s, m) for s, (_, _, arm) in SEATS.items() if arm == "auto" for m in DATA}
        rows = waves(ok)
        self.assertEqual(paired(rows, "tests", "auto"), (16, 2 / 256))
        self.assertEqual(paired(rows, "tests", "ask"), (0, 1))
        self.assertEqual(transition(set(), ok, "auto", 1), (0, 8, 8, 0))
        self.assertEqual(transition(ok, set(), "auto", "B"), (8, 0, 0, 8))

    def test_delivery_matches_terminal(self):
        from trials.hints.delivery import audit

        data = {(r["arm"], r["position"]): r for r in audit()}
        self.assertEqual(len(data), 6)
        for group in ARMS:
            later = data[group, 2]
            self.assertEqual(later["changed"], 0)
            if group != "tests":
                self.assertEqual(later["zero_checks"], 8)
                self.assertEqual(later["feedback_tokens"], later["feedback_on_empty"])
        self.assertEqual(sum(r["changed"] for r in data.values()), 14)
