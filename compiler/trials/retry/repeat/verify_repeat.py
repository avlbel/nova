"""Audit the new schedule and rejection of malformed controls and stale binaries."""
from collections import Counter
import csv
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from meter import (OLD, SEEDS, PILOT, COMPILE, b, bench, tail, binaries, controls,
                   match, preliminary, schedule)
from repeat_score import archived, series


class Audit(unittest.TestCase):
    def test_rounds(self):
        both = ("inplace","value")
        main = [("inplace","inplace"),("inplace","value"),*product(both,("stock","join","word","bound")),
                ("word","bound"),("join","bound")]
        for seeds,func,pairs in ((PILOT,controls,list(zip(both,both))),(SEEDS,schedule,main)):
            groups = {(*pre,a,n) for pre in product(b.tasks,b.CC,range(6),("short","wide")) for a,n in pairs}
            for seed in seeds:
                counts = Counter()
                visits = set()
                for s,i,*key,direction in func(seed):
                    assert s==seed and 0<=i<96 and tuple(key) in groups and direction in ("AB","BA")
                    counts[tuple(key),direction] += 1
                    visits.add((i,*key))
                self.assertEqual(len(visits),96*len(groups))
                self.assertEqual(len(counts),2*len(groups))
                self.assertEqual(set(counts.values()),{48})
        for seed in COMPILE:
            self.assertEqual(len(list(b.orders(seed))),384)

    def test_archives(self):
        stamps = binaries(OLD/"timings",b.SEEDS)
        self.assertEqual(len(stamps),144)
        archived(stamps)
        summary = list(series(OLD/"score",b.SEEDS,24))
        self.assertEqual(sum(r["outside"] for r in summary if r["base"]=="value"),2)
        key = ("batch","gcc",0,"bound")
        match(key,stamps[key],stamps)
        bad = dict(stamps[key],sha="0"*64)
        self.assertRaises(AssertionError,match,key,bad,stamps)
        self.assertRaises(AssertionError,archived,dict(stamps)|{key:bad})

    def test_pilot(self):
        seed = PILOT[0]
        with TemporaryDirectory() as work:
            folder = Path(work)
            warm = [dict(task=t,cc=cc,block=k,name=n,part=p,seed=seed,ns=1,wall=1,kib=10)
                    for t,cc,k,n in b.keys() for p in bench.PARTS]
            b.save_csv(folder/f"warm-{seed}.csv",warm)
            path = folder/f"pairs-{seed}.csv"
            def write(rows):
                with path.open("w",newline="") as out:
                    writer = csv.writer(out)
                    writer.writerow(tail.PAIR)
                    writer.writerows(rows)
            raw = [[*r,100,95 if r[-1]=="AB" else 105,200,200,10,20] for r in controls(seed)]
            write(raw)
            rows,verdict = preliminary(folder,seed)
            assert all((r["AB"],r["BA"],r["ratio"])==(.95,1.05,1) for r in rows)
            self.assertEqual(verdict,dict(controls=0,peak=20,missing=0))
            write(raw[:-1])
            self.assertRaises(ValueError,preliminary,folder,seed)
            raw[0][8] = "BA" if raw[0][8]=="AB" else "AB"
            write(raw)
            self.assertRaises(AssertionError,preliminary,folder,seed)
            raw = [[*r,100,106,200,200,10,20] for r in controls(seed)]
            raw[0][-2:] = [0,32769]
            write(raw)
            self.assertEqual(preliminary(folder,seed)[1],dict(controls=96,peak=32769,missing=1))
            raw[0][9] = 201
            write(raw)
            self.assertRaises(AssertionError,preliminary,folder,seed)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
