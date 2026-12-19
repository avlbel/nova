"""Audit the sequential workspace, hidden observations and native archive."""

import unittest
from collections import Counter

from impact.terms.registry import Version, dump, resolve
from trials.fields.case import ARMS, KEYS, MODULES, SEATS, SLICES, contract, draft, module, upstream
from trials.fields.play import answer, current, delivery, submitted


class FieldsTests(unittest.TestCase):
    def test_delivery(self):
        for series in "AB":
            last = None
            for i in "123":
                m = series + i
                self.assertEqual(delivery(m, "tests"), (None, None, ""))
                previous, v, msg = delivery(m, "link")
                self.assertEqual(last, previous)
                self.assertEqual(Version(dump(contract(m))), v)
                self.assertEqual(resolve(v, msg, previous), v)
                self.assertEqual((v, msg) == delivery(m, "full")[1:], i == "1")
                self.assertEqual(v == previous, i == "2")
                last = v

    def test_limit_and_phase(self):
        log = [dict(status="start", module="A1", args=["start"], charges={"A1": 0})]
        self.assertEqual(answer("B", log, ["read", *KEYS["A"]], len)[0], "denied")
        self.assertEqual(answer("B", log, ["final", "same"], len)[0], "denied")
        log.append(dict(status="first", module="A1", args=["first", "x"], charges={}))
        self.assertEqual(answer("B", log, ["first", "x"], len)[0], "denied")
        log.append(dict(status="final", module="A1", args=["final", "same"], charges={}))
        self.assertEqual(current("B", log), "A2")
        self.assertEqual(submitted("A1", log, "final"), "x")
        self.assertIsNone(submitted("A2", log, "first"))

    def test_roster_and_safe_expressions(self):
        for block in range(6):
            self.assertCountEqual([v[2] for v in SEATS.values() if v[0] == block], ARMS)
        for m in MODULES:
            self.assertEqual(len(set(KEYS[m[0]])), 24)
            self.assertEqual(len(set(row[0] for row in SLICES[m])), 3)
            for code in (upstream(m), draft(m)):
                self.assertIn("return " + code, module(m, code))
            for bad in ("", "x\n", "x//1", "x /* x", "000", "100000", "return 2", "x}"):
                with self.assertRaises(ValueError):
                    module(m, bad)

    def test_domain_and_failures(self):
        from trials.fields.oracle import arithmetic, grade

        for m in ("A1", "B3"):
            self.assertEqual(grade(m, arithmetic(m))[0], "ok")
            result = grade(m, draft(m))
            self.assertEqual(result[0], "wrong")
            self.assertTrue(all(result[k] > 0 for k in (1, 3, 4, 5)))
            self.assertEqual(result[2], 0)
            self.assertEqual(result[6:], (0, 0))
            self.assertEqual(grade(m, None)[0], "missing")

    def test_primary_score(self):
        from trials.fields.measure import ORDERS, qualifies, outcomes

        stats = {k: (1.10, 32768) for k in ORDERS}
        self.assertTrue(qualifies(stats, 1.10))
        self.assertFalse(qualifies({ORDERS[0]: (1.0, 1)}, 1.10))
        for bad in ((1.10001, 32768), (1.0, 32769)):
            self.assertFalse(qualifies(stats | {ORDERS[1]: bad}, 1.10))
        costs = [
            dict(arm="tests", seat=s, block=i, total=n)
            for i, (s, n) in enumerate(zip("BE", (120, 300)))
        ]
        result = list(outcomes(costs, {("B", "A1"): "one"}, {"one": stats}))
        self.assertEqual(result[0]["cost"], 420)
        self.assertIsNone(result[1]["cost"])

    def test_archive(self):
        from trials.fields.measure import HERE, replay
        from trials.fields.score import sessions, tables

        logs, _ = sessions()
        self.assertEqual(Counter(SEATS[s][2] for s in logs), Counter({a: 6 for a in ARMS}))
        costs, matches = tables()
        self.assertEqual(len(costs), 18)
        owners, stats = replay(HERE / "native")
        self.assertEqual(
            set(owners),
            {(s, m) for (s, m, stage), (_, ok) in matches.items() if stage == "final" and ok},
        )
        self.assertLessEqual(set(owners.values()), stats.keys())

    def test_lossless_view_and_damaged_rows(self):
        from trials.fields.display import encode, restore, requirements

        original = (
            "rule 4 неизвестно\n"
            "a 0..31 выполнено прочих 0\n"
            "b 0..31 неизвестно отказ\n"
            "c 0..31 выполнено прочих 0\n"
            "d 0..40 нарушено требуется 2=3→4 нет получено 2=3→5 прочих 0"
        )
        roster = list("abcd")
        compact = encode(original)
        self.assertIn("кроме следующих строк", compact)
        self.assertEqual(restore(compact, roster, original), original)
        self.assertIn('"change":[2,3,4]', requirements(original).body)
        rejected = [
            compact.replace("b 0..31 неизвестно отказ\n", ""),
            compact + "\n" + compact.splitlines()[2],
            compact.replace("0..40", "0..39"),
            compact.replace("2=3→4", "2=3→5"),
        ]
        for case in rejected:
            with self.assertRaises(ValueError):
                restore(case, roster, original)
        with self.assertRaises(ValueError):
            restore(compact, roster[::-1], original)
        with self.assertRaises(ValueError):
            requirements(original.replace("2=3→4", "bad"))
