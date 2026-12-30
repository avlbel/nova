"""Audit schedule, time units and cutoffs without running native code."""
from collections import Counter
from fractions import Fraction
from itertools import product
import unittest

import diagnostic_score as s
import diagnose as d


class Diagnostic(unittest.TestCase):
    def test_schedule(self):
        for seed in d.SEEDS:
            visits,counts = set(),Counter()
            for actual,i,t,cc,k,p,a,n,direction in d.schedule(seed):
                assert actual==seed and a==n and direction in ("AB","BA") and 0<=i<96
                visits.add((i,t,cc,k,p,n))
                counts[i//8,t,cc,k,p,n,direction] += 1
            self.assertEqual(visits,set(product(range(96),("batch","generate"),("gcc","clang"),
                                               (0,5),("short","wide"),("inplace","value"))))
            self.assertEqual(len(counts),768)
            self.assertEqual(set(counts.values()),{4})

    def test_clock(self):
        values = [10,10000,501,2,7,0,1]
        record = dict(zip(d.MEASURES,values,strict=True))
        self.assertEqual(s.read(record,""),dict(inner=10,wall=10000,kib=501,cpu=9000,vol=0,forced=1))
        self.assertRaises(AssertionError,d.validate,[11,10,501,2,7,0,1])
        self.assertRaises(AssertionError,d.validate,[10,10000,501,0,0,0,1])
        self.assertRaises(AssertionError,d.validate,[10,10000,501,2,7,0,-1])
        self.assertEqual(s.p90(list(range(10,0,-1))),9)

    def test_direction(self):
        x = dict(inner=100,wall=400,cpu=300,kib=100,vol=1,forced=0)
        y = dict(x,inner=105,wall=800,cpu=450)
        pairs = [(order,x,y) for order in ["AB","BA"]*48]
        row = s.group(pairs)
        self.assertEqual(row["inner"],1.05)
        self.assertTrue(row["inner_ok"])
        self.assertFalse(row["cpu_ok"])
        self.assertEqual(row["wall_mid"],2)
        self.assertEqual(s.stats(pairs)["vol_n"],192)
        self.assertTrue(s.reduced(Fraction(2),Fraction(3,2)))
        self.assertFalse(s.reduced(Fraction(2),Fraction(151,100)))
        reverse = s.group([(o,b,a) for o,a,b in pairs])
        self.assertEqual(reverse["wall"],.5)
        self.assertEqual(reverse["wall_mid"],2)

    def test_compiler_identity(self):
        self.assertEqual(len(d.stamps()),16)
        self.assertEqual(d.bench.digest(d.meter_source()),
                         "b48fee362db902398f3ee10f6d4d867ea93b68613946654b59e78ad07f28f835")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
