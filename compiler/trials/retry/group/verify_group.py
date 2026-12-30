"""Audit dispatch selection, table contents, partial proofs and balancing."""
from collections import Counter
import json
from itertools import product
import unittest

import combined as g
import group_trial as run
from independent import PROGRAM

PROFILE = (run.old.HERE/"profile.nova").read_text()


def edited(text,before,after):
    assert before in text
    return text.replace(before,after,1)


def facts(text,owner):
    c = g.passing.Compiler(text,opt_ranges=True)
    lib = c.build(library=True)
    _,plan = g.t.choose(c,lib,owner,levels=1)
    root, = plan[owner]
    zero = g.bound.owner_fields(c,root,owner=owner,array=True)
    proof = g.bound.node_proof(c,root,zero)
    return g.discover(c,root,{id(x) for hits in proof.values() for k,x in hits if k==root})


class Audit(unittest.TestCase):
    def fallback(self,text,owner):
        before = g.t.emit(text,owner,levels=1)[0]
        for mode in g.MODES:
            with self.subTest(mode=mode):
                self.assertEqual(g.emit(text,owner,mode),(before,{}))

    def test_domain(self):
        for text,owner,sets,above in (
                (PROFILE,"scan",(range(97,123),range(65,91),range(48,58),{95}),0),
                (PROGRAM,"walk",({0,9},range(12,128),set()),4)):
            group = facts(text,owner)
            expected = bytes(sum((x in values)<<i for i,values in enumerate(sets)) for x in range(256))
            self.assertEqual((group.table,group.above),(expected,above))
            for mode in g.MODES:
                code,plan = g.emit(text,owner,mode)
                self.assertTrue(plan)
                self.assertEqual(code.count("slot_"+group.target+"(slot);"),
                                 len(sets) if mode=="table" else 1)
                if mode=="compute":
                    self.assertNotIn("category[",code)
                else:
                    array = code.split("category[256] = {",1)[1].split("};",1)[0]
                    self.assertEqual(bytes(int(x) for x in array.split(",") if x.strip()),expected)
                    self.assertIn(f"] : {above};",code)

    def test_renamed(self):
        text = "\n\n"+PROFILE.replace("lower","small").replace("step","visit").replace(
            "extend_word","extend").replace("byte","symbol").replace("scan","consume")
        for mode in g.MODES:
            code,plan = g.emit(text,"consume",mode)
            info = plan["consume"]["visit"]
            self.assertEqual(info["target"],"extend")
            self.assertEqual(info["fields_by_bit"][0],"small")
            self.assertIn(',"overflow","73:19"',code)

    def test_refusals(self):
        for before,after in (
                ("symbol == 9","symbol >= 250"),
                ("band = t.band","thin = t.thin"),
                ("symbol > 255","symbol > 256"),
                ("symbol == 9","symbol / 1 == 9"),
                ("symbol == 9","symbol == 09"),
                ("t.large + 1","t.large + 2"),
                ("return observe(t)","return classify_alternate(t)"),
                ("return observe(t)\n    }","return observe(t)\n    } else { t.stamp = 0 }"),
                ("if symbol >= 12","t.missed = t.missed + 1\n    if symbol >= 12")):
            text = edited(PROGRAM,before,after)
            if "classify_alternate" in text:
                text += "\nfn classify_alternate(x: Tally) -> Tally { return x }\n"
            with self.subTest(after=after):
                self.fallback(text,"walk")

    def test_unchanged(self):
        raw,_,_ = run.sources()
        c = g.passing.Compiler(PROFILE,opt_ranges=True)
        c.build(library=True)
        for mode in g.MODES:
            for fn,body in c.done.items():
                if fn!="scan":
                    self.assertEqual(raw[mode].count(body),1)
            def checks(name):
                return Counter(line.rsplit(',"',1)[-1] for line in raw[name].splitlines()
                               if line.startswith("check("))
            self.assertEqual(checks(mode),checks("count_root"))

    def test_schedule(self):
        with run.study():
            for seed in run.SEEDS:
                seen,visits = Counter(),set()
                for s,i,cc,p,a,n,d in run.ct.schedule(seed):
                    assert s==seed and d in ("AB","BA") and 0<=i<96
                    seen[i//8,cc,p,a,n,d] += 1
                    visits.add((i,cc,p,a,n))
                self.assertEqual(len(visits),11904)
                self.assertEqual(len(seen),2976)
                self.assertEqual(set(seen.values()),{4})
                for cc in run.base.CC:
                    orders = [n for s,c,_,_,n in run.matrix.orders(seed) if c==cc]
                    self.assertEqual(Counter((i%6,n) for i,n in enumerate(orders)),
                                     Counter(product(range(6),run.NOVA)))
                    adjacent = [(a,n) for i,(a,n) in enumerate(zip(orders,orders[1:])) if i%6!=5]
                    self.assertEqual(Counter(adjacent),Counter((a,n) for a in run.NOVA for n in run.NOVA if a!=n))

    def test_archives(self):
        with run.study():
            raw,ref = run.checked()
        rows = [json.loads(l) for l in (g.HERE/"boundaries.jsonl").read_text().splitlines()]
        prior = json.loads((run.COUNTS/"boundaries.jsonl").read_text().splitlines()[0])
        for r,(n,cc,san) in zip(rows,product(g.MODES,run.base.CC,(False,True)),strict=True):
            self.assertEqual((r["name"],r["cc"],r["san"]),(n,cc,san))
            self.assertEqual(r["source"],ref[cc,n]["source"])
            for k in ("feed","reply","cases","public","owner"):
                self.assertEqual(r[k],prior[k])
            self.assertEqual([(t["changed"],t["pos"]) for t in r["word"]],[(True,"30:36"),(False,"71:19")])
        data = json.loads((g.HERE/"audit.json").read_text())
        self.assertEqual((data["cases"],data["traps"],data["builds"],data["refusals"]),(1027,2,16,21))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
