"""Frozen P3 authorship protocol, grades and performance eligibility."""
from collections import Counter
import unittest

from trials.pick.case import METHODS, SEATS, branches, parse
from trials.pick.measure import outcomes, schedule, win
from trials.pick.oracle import fixed, grade, level
from trials.pick.play import answer, submitted
from trials.pick.programs import final_programs
from trials.pick.score import sessions, tables


class Pick(unittest.TestCase):
    def test_schedule(self):
        apps, owners = final_programs()
        self.assertEqual(len(apps), 20)
        self.assertEqual(len(owners), 54)
        counts = Counter((r["name"], r["order"], r["flip"]) for r in schedule(apps))
        self.assertEqual(len(counts), 80)
        self.assertEqual(set(counts.values()), {15})
        self.assertEqual({k[-1] for k in counts}, {0, 1})

    def test_balanced(self):
        logs, sealed = sessions()
        self.assertEqual(len(logs), 18)
        for block in range(6):
            seats = [s for s,(i,_,_) in SEATS.items() if i == block]
            self.assertEqual({SEATS[s][2] for s in seats}, set(METHODS))
            self.assertEqual(len({sealed["packets"][s] for s in seats}), 1)
        self.assertEqual(len(set(sealed["packets"].values())), 6)

    def test_reports(self):
        logs, _ = sessions()
        for seat, log in logs.items():
            block, order, arm = SEATS[seat]
            first = next(i for i,e in enumerate(log) if e["status"] == "first")
            self.assertEqual(answer(seat, log[:first], ["report", "A"],len)[0], "denied")
            self.assertEqual(answer(seat, log[:-1], ["report", "A"],len)[0], "denied")
            self.assertEqual(answer(seat, log[:-1], ["read","X","y"],len)[0], "denied")
            if arm == "ask":
                self.assertEqual(submitted(order,log,"final"),submitted(order,log,"first"))

    def test_fragment(self):
        for bad in ("", "if x == 721 { return 0 }", "if x == 721 { return 97 }",
                    "if x == 721 { return 07 }", "if x == 720 { return 7 }", "x"*251,
                    branches("A")+"\n",branches("A")+"||"+branches("A")):
            with self.assertRaises(ValueError):
                parse("A",bad)
        self.assertEqual(parse("A",fixed("A")), [(721,51),(1382,70)])

    def test_private_checks(self):
        self.assertEqual(level("B",3329),4)
        self.assertEqual(grade("B",fixed("B").replace("57","49")), ("wrong",0,0,1,0,0))
        self.assertEqual(grade("C",branches("C",True)), ("wrong",0,2,0,2,0))
        self.assertEqual(grade("A",fixed("A",True))[0],"ok")
        self.assertEqual(grade("A",fixed("A")+"|"+fixed("A").split("|")[0])[-1],1)

    def test_zero_and_costs(self):
        costs,_ = tables()
        rows = outcomes(costs,{}, {})
        self.assertTrue(all(r["per"] is None for r in rows))
        self.assertFalse(win(rows))
        self.assertEqual(rows[0]["total"],8678)
        _, owners = final_programs()
        good = {key:{"random":(1.1,32768),"grouped":(1.1,32768)} for key in owners.values()}
        full = outcomes(costs,owners,good)
        self.assertTrue(all(r["complete"]==6 and r["qualified"]==18 for r in full))
        self.assertFalse(win(full))
        good[owners["A","B"]]["random"] = (1.11,100)
        partial = outcomes(costs,owners,good)
        self.assertEqual([r["qualified"] for r in partial], [12]*3)
        self.assertEqual([r["total"] for r in partial], [r["total"] for r in full])
        self.assertEqual(outcomes(costs,owners,good,1.25), full)
        self.assertEqual(outcomes(costs,owners,good,exclude=0)[0]["qualified"],10)

    def test_lossless_groups(self):
        from trials.pick.fold import expand, fold
        report = "\n".join([
            "rule 6 неизвестно", "x 0..127 выполнено прочих 0", "y 0..127 выполнено прочих 0",
            "z 0..255 выполнено прочих 0", "p 0..255 неизвестно unsupported call",
            "same 0..255 выполнено требуется 2=3→4 да прочих 0",
            "risk 0..255 нарушено прочих 1 пример 7=zero divisor@1:4→zero divisor@2:4"])
        short = fold(report)
        self.assertIn("0..127 выполнено прочих 0 для x y",short)
        self.assertEqual(expand(short),report)
        for tail in ("x", "x x", "x y bad", ""):
            with self.assertRaises(ValueError):
                expand(short.replace("для x y", "для "+tail))
        unknown = "? 0 неизвестно invalid budget"
        self.assertEqual(expand(fold(unknown)),unknown)
