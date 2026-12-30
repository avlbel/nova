"""Audit the new arm order and the controls for the counter proof."""
from collections import Counter
from itertools import product
import unittest

import bound_score as b


class Schedule(unittest.TestCase):
    def test_pairs(self):
        expected = [("inplace","inplace"),("inplace","value"),
                    *product(("inplace","value"),("stock","join","word","bound")),
                    ("word","bound"),("join","bound")]
        self.assertEqual(list(b.PAIRS),expected)
        for seed in b.SEEDS:
            actual = Counter(x[2:] for x in b.schedule(seed))
            self.assertEqual(len(actual),1152)
            for t,cc,k,p,(a,n),o in product(b.tasks,b.CC,range(6),("short","wide"),
                                             expected,("AB","BA")):
                self.assertEqual(actual[t,cc,k,p,a,n,o],12)

    def test_orders(self):
        for seed in b.COMPILE:
            groups = Counter((t,cc,k,n,j) for _,_,_,t,cc,k,n,j in b.orders(seed))
            self.assertEqual(len(groups),384)
            self.assertEqual(set(groups.values()),{1})
            self.assertEqual(set(n for _,_,_,n,_ in groups),set(b.NOVA))

    def test_decision(self):
        controls = [dict(task=t,base="inplace",name="inplace",ratio=1)
                    for t in b.tasks for _ in range(48)]
        direct = {(t,cc,a):dict(task=t,cc=cc,base=a,name="bound",mid=b.tail.HIGH,worst=b.tail.HIGH)
                  for t,cc,a in product(b.tasks,b.CC,("word","join"))}
        times = [dict(task=t,cc=cc,name="bound",worst=1,to_stock=.5,peak=32768,missing=False)
                 for t,cc in product(b.tasks,b.CC)]
        build = [dict(row,worst=2,size=1.5) for row in times]
        def decide():
            return b.decision(controls,times,list(direct.values()),build)["overall"]["all_pass"]

        self.assertFalse(decide())
        direct["batch","gcc","word"]["mid"] = b.tail.LOW
        self.assertTrue(decide())
        direct["generate","clang","join"]["worst"] = 1.051
        self.assertFalse(decide())


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
