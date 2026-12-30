"""Domain, fallback, schedule and rejection tests without toolchains."""
from collections import Counter
from itertools import permutations
import unittest

import lookup
import timing as t
from controls import old

SOURCE = (old.HERE/"profile.nova").read_text()


def compile_one(source,owner="scan",level=0):
    c = lookup.passing.Compiler(source,opt_ranges=True)
    stock = c.build(library=True)
    carry,plan = lookup.passing.choose(c,stock,owner,levels=level)
    assert plan
    return carry,lookup.choose(c,stock,owner,levels=level)


class Predicate(unittest.TestCase):
    def test_exact(self):
        for level in (0,1):
            carry,(code,plan) = compile_one(SOURCE,level=level)
            self.assertNotEqual(carry,code)
            info = plan["scan"]["step"]
            self.assertEqual(info["bits"],7)
            flags = bytes.fromhex(info["flags"])
            self.assertEqual(len(flags),256)
            for x in [*range(512),2**64-1]:
                fields = (x==10,97<=x<=122,65<=x<=90,48<=x<=57,x==95,x in (32,9),x>=128)
                self.assertEqual(flags[x] if x<256 else info["above"],
                                 sum(1<<i for i,f in enumerate(fields) if f))

    def test_renamed(self):
        text = SOURCE.replace("byte","input").replace("step","next").replace("scan","walk")
        _,(_,plan) = compile_one(text,"walk")
        self.assertEqual(plan["walk"]["next"]["param"],"input")

    def test_fallback(self):
        for condition in ("byte == 256","byte == 255 + 1","byte / 3 == 3",
                          "byte == s.bytes","byte == 0 || s.bytes / byte == 10"):
            with self.subTest(condition=condition):
                carry,result = compile_one(SOURCE.replace("byte == 10",condition))
                self.assertEqual(result,(carry,{}))

    def test_width(self):
        extra = "if byte == 255 { return clear_line(s) }\n    "
        for n in (1,2):
            carry,(code,plan) = compile_one(SOURCE.replace("if byte == 10",n*extra+"if byte == 10"))
            if n==1:
                self.assertEqual(plan["scan"]["step"]["bits"],8)
            else:
                self.assertEqual((code,plan),(carry,{}))

    def test_limits(self):
        text = SOURCE.replace("byte == 10","byte > 255 || byte != 0 && byte < 10")
        _,(_,plan) = compile_one(text)
        info = plan["scan"]["step"]
        self.assertEqual(info["above"],65)
        self.assertEqual(bytes.fromhex(info["flags"])[255],64)


class Design(unittest.TestCase):
    def test_order(self):
        with t.experiment():
            for seed in t.SEEDS:
                for cc in t.CC:
                    grid = [[k[-1] for k in t.orders(seed) if k[1:3]==(cc,i)] for i in range(6)]
                    self.assertEqual([sorted(col) for col in zip(*grid)],[sorted(t.NOVA)]*6)
                    pairs = [(a,b) for row in grid for a,b in zip(row,row[1:])]
                    self.assertEqual(Counter(pairs),Counter(permutations(t.NOVA,2)))
                self.assertEqual(len(set(t.groups())),112)
                self.assertEqual(Counter(k[2:] for k in t.original.schedule(seed)),
                                 Counter({(*g,o):15 for g in t.groups() for o in ("AB","BA")}))

    def test_gates(self):
        cells = [dict(cc=cc,name=n,base=a,part=p,ratio=1 if n=="inplace" else .95,
                      unknown=0,peak=32768,versus_stock=.5)
                 for _ in t.SEEDS for cc,p,a,n in t.groups()]
        costs = [dict(cc=c,name=n,ratio=2,size=1.5) for c in t.CC for n in t.EXTRA for _ in t.SEEDS]
        self.assertTrue(all(g["passed"] for g in t.decisions(cells,costs)))
        def fail(row,key,value,gate):
            before = row[key]
            row[key] = value
            result = t.decisions(cells,costs)[0]
            self.assertFalse(result[gate] or result["passed"])
            row[key] = before
        rows = [r for r in cells if r["cc"]=="gcc" and r["name"]=="lookup"]
        direct = [r for r in rows if r["base"]=="carry"]
        fail(next(r for r in direct if r["part"]=="shuffle"),"ratio",.951,"effect")
        fail(next(r for r in direct if r["part"]=="source"),"ratio",1.051,"effect")
        fail(rows[0],"ratio",1.101,"tables")
        fail(rows[0],"versus_stock",.501,"stock")
        fail(costs[0],"ratio",2.01,"build")
        fail(costs[0],"size",1.501,"size")
        fail(cells[0],"ratio",.949,"controls")
        fail(cells[0],"peak",32769,"memory")
        fail(cells[0],"unknown",1,"memory")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
