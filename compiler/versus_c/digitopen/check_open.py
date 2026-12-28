"""Small controls for the open prefix, phase limits and archive matching."""
from collections import Counter
from itertools import product
import unittest

import open_time as trial
from open_time import grid, rt
import open_cost


class Open(unittest.TestCase):
    def test_allowed_region(self):
        for task, source in trial.PROGRAMS.items():
            window, decision = trial.generate(source, "window")
            defer, got = trial.generate(source, "defer")
            self.assertEqual(got, decision)
            trial.open_delta.check_scan(window, defer)
            for before, after in (("nv_stop;", "nv_pairs;"), ("-nv_delta_0", ""),
                                  ("nv_z_0<", "nv_z_0<="), ("nv_z_0>=", "nv_z_0>"),
                                  ("& -nv_take", "& nv_take"), ("nv_hits=0", "nv_hits=1"),
                                  ("nv_pairs <", "nv_pairs <="), ("--nv_back", "nv_back--")):
                self.assertIn(before, defer)
                with self.assertRaises((AssertionError, ValueError)):
                    trial.open_delta.check_scan(window, defer.replace(before, after))

    def test_isolation(self):
        original = trial.open_scan.candidate.digits01._Prefix.emit
        src = trial.PROGRAMS["T"].replace("524288", "3")
        old, decision = trial.generate(trial.PROGRAMS["T"], "window")
        results = []
        for mode in trial.open_scan.MODES:
            with trial.open_scan.compiler(mode):
                c, _ = trial.ir01.optimize(src, library=True, compact=True, digits=True)
                results.append((c.build(True), c.trace["work"]["digits"]))
                self.assertFalse(results[-1][1]["applied"])
            self.assertIs(original, trial.open_scan.candidate.digits01._Prefix.emit)
        self.assertEqual(results, [results[0]]*3)
        self.assertEqual(trial.generate(trial.PROGRAMS["T"], "window"), (old, decision))

    def test_schedule(self):
        with trial.experiment():
            for seed in trial.SEEDS:
                got = Counter(tuple(row[k] for k in ("cc","task","order","app","ref","flip"))
                              for row in rt.schedule(seed))
                self.assertEqual(sum(got.values()), 23936)
                self.assertEqual(got, {(c,t,k,a,b,f):16 for c,t,k,(a,b),f
                                      in product(rt.CC,rt.TASKS,grid.ORDERS,trial.PAIRS,(0,1))})
            self.assertEqual(len(trial.expected(trial.sources())), 10)
        with open_cost.costs():
            self.assertEqual(len(open_cost.price.prepare()[0]), 30)
            for seed in open_cost.SEEDS:
                cells = Counter((p["phase"],p["task"],p["kind"],p["app"],p["flip"])
                                for p in open_cost.price.schedule(seed))
                self.assertEqual(sum(cells.values()), 1152)
                self.assertTrue(all(v==(16 if k[0]=="generate" else 8) for k,v in cells.items()))

    def test_limits(self):
        for label in ("early","none","17","split"):
            w = .75 if label in ("early","none") else 1.05
            base = {("gcc","S",label,a,b):
                    (w if b == "window" and a == "defer" else
                     1.10 if b in ("c","record") and a == "defer" else 1.,
                     400,32768)
                    for a,b in trial.PAIRS}

            def result(app, ref, row):
                other = dict(base)
                other["gcc","S",label,app,ref] = row
                return trial.gates("gcc","S",label,[base,other])

            self.assertEqual(result("c","c",(.95,12,25))[2:], (0,True,True))
            self.assertEqual(result("defer","window",(w+1e-8,20,20))[3:], (False,True))
            self.assertEqual(result("defer","defer",(1.06,22,32769))[1:],
                             (32769,1,True,label=="17"))
            for ref in ("c","record"):
                self.assertEqual(result("defer",ref,(1.100001,40,41))[-1], label=="17")

    def test_anchors(self):
        key = ("gcc","T","local")
        row = dict.fromkeys(trial.FIELDS,"x")
        good = ("A",{key:row},{})
        trial.verify_runs([good,good],[good,good])
        for bad in (("B",good[1],{}), ("A",{key:dict(row,binary="y")},{})):
            with self.assertRaises(AssertionError):
                trial.verify_runs([good,bad],[good,good])
            with self.assertRaises(AssertionError):
                trial.verify_runs([good,good],[bad,bad])


if __name__ == "__main__":
    unittest.main()
