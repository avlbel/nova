"""Synthetic full-schedule replay. No saved native observations or compiler needed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import report as r


def fixture(work):
    refs = {}
    for k in r.keys():
        refs[k] = dict(source="a"*64, object="b"*64, text=100,
                       public=1 if k[-1] in r.C else 26, exports="c"*64)
    (work/"env.json").write_text(json.dumps(dict(affinity=[0],cpu="fake",platform="x86_64",
                                                python="3.12",flags=["-O3"],tools=dict.fromkeys(r.CC,"cc"),
                                                start="2026-01-01T10:00:00",end="2026-01-01T11:00:00")))
    for seed in r.COMPILE:
        # Medians of within-round ratios differ here from ratios of absolute medians.
        rows = []
        for order in r.orders(seed):
            duration = 100
            if order[-2]=="stock":
                duration = (100,100,100,200,200,200)[order[1]]
            rows.append(dict(zip(r.COST,(*order,duration,"b"*64),strict=True)))
        r.save_csv(work/f"times-{seed}.csv",rows)
    for seed in r.SEEDS:
        builds, warm, pairs = [], [], []
        for k in r.keys():
            t,cc,b,n = k
            builds.append(dict(task=t,cc=cc,block=b,name=n,seed=seed,emit_ns=1,
                               unit_ns=10,sha="e"*64,bytes=1000,**refs[k]))
            for p in r.PARTS:
                warm.append(dict(task=t,cc=cc,block=b,name=n,part=p,seed=seed,ns=2,wall=3,kib=100))
        for line in r.schedule(seed):
            a,n,d = line[-3:]
            # Give carry_fast a passing median but one bad direct group in one compiler.
            an,bn = 100,100
            if a in r.C and n=="stock":
                bn = 200
            if a not in r.C:
                bn = 80 if d=="AB" else 90
                if n=="carry_fast" and line[3:6]==(r.CC[0],0,r.PARTS[0]) and seed==r.SEEDS[0]:
                    bn = 106
            pairs.append(dict(zip(r.PAIR,(*line,an,bn,201,201,10,20),strict=True)))
        for title,rows in (("builds",builds),("warm",warm),("pairs",pairs)):
            r.save_csv(work/f"{title}-{seed}.csv",rows)
    return refs


class Report(unittest.TestCase):
    def test_replay(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            refs = fixture(folder)
            out = folder/"score"
            with patch.object(r,"reference",return_value=refs), patch.object(r,"known",return_value={}):
                result = r.process(folder,folder,folder,out)
            self.assertEqual(len(r.table(out/"cells.csv")),816)
            costs = r.table(out/"costs.csv")
            self.assertEqual(len(costs),144)
            for x in costs:
                self.assertEqual(float(x["ratio"]),1 if x["name"]=="stock" else .75)
            self.assertTrue(result["targeted_fast"]["all_pass"])
            self.assertFalse(result["carry_fast"]["direct"])
            self.assertTrue(result["carry_fast"]["half"])
            self.assertTrue(result["stock_fast"]["hypothesis"])
            self.assertNotIn("half",result["stock_fast"])
            direct = r.table(out/"direct.csv")
            self.assertEqual(len(direct),6)
            for x in direct:
                self.assertAlmostEqual(float(x["mid"]),.85)
                self.assertEqual(int(x["peak"]),100)
                if x["name"]!="carry_fast":
                    self.assertEqual((float(x["AB"]),float(x["BA"])),(.8,.9))

    def test_damage(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            refs = fixture(folder)
            for file,field,value in (("cost","object","d"*64),("cost","ns","0"),
                                     ("builds","sha","f"*64),("builds","public","100"),
                                     ("pairs","a_ns","0"),("pairs","part","swap"),
                                     ("warm","wall","1")):
                with self.subTest(file=file,field=field):
                    path = folder/(f"times-{r.COMPILE[0]}.csv" if file=="cost" else f"{file}-{r.SEEDS[1]}.csv")
                    raw = path.read_bytes()
                    try:
                        rows = r.table(path)
                        rows[0][field] = value
                        path.unlink()
                        r.save_csv(path,rows)
                        with self.assertRaises(AssertionError):
                            if file=="cost":
                                r.costs(folder,refs)
                            else:
                                r.execution(folder,refs,{})
                    finally:
                        path.write_bytes(raw)
            with self.assertRaises(AssertionError):
                r.execution(folder,refs,{next(iter(refs)):dict(sha="0"*64)})
            path = folder/f"pairs-{r.SEEDS[1]}.csv"
            lines = path.read_text().splitlines(True)
            path.write_text("".join(lines[:-1]))
            with self.assertRaises(ValueError):
                r.execution(folder,refs,{})

    def test_controls(self):
        controls = [dict(base="inplace",name="inplace",ratio=1.) for _ in range(48)]
        direct = [dict(cc=cc,name=n,mid=.95,worst=1.05) for cc in r.CC for n in r.FAST]
        overview = [dict(x,worst=1.10,to_stock=.50,peak=32768,missing=False) for x in direct]
        build = [dict(x,worst=2.,size=1.5) for x in direct]

        def result():
            return r.decision(controls,overview,direct,build)[r.FAST[0]]

        self.assertTrue(result()["all_pass"])
        build[0]["size"] = 1.50001
        self.assertTrue(result()["hypothesis"])
        self.assertFalse(result()["all_pass"])
        overview[0]["missing"] = True
        self.assertFalse(result()["hypothesis"])
        overview[0]["missing"] = False
        controls[0]["ratio"] = .94999
        self.assertTrue(result()["direct"])
        self.assertFalse(result()["hypothesis"])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
