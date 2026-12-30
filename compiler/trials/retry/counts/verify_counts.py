"""Additional independent program, corrupted identities and run order."""
from collections import Counter
import unittest
from unittest.mock import patch

import transition as t
import counter_example as tiny
from count_trial import SEEDS, ALL, NOVA, base, old, schedule, study, matrix


class Counters(unittest.TestCase):
    def test_edits(self):
        tiny.check()

    def test_ids(self):
        self.assertEqual(t.selected(["x","x","x"],{0:8,1:9,2:10},{8,10}),{0,2})
        for sites in ( {0:7},{-1:8},{1:8},{0:8,1:8} ):
            with self.assertRaises(t.passing.Skip):
                t.selected(["x"],sites,{8})

    def test_fallback(self):
        carry,plan = t.passing.emit(tiny.SRC,"walk")
        self.assertTrue(plan)
        with patch.object(t,"selected",side_effect=t.passing.Skip):
            self.assertEqual(t.emit(tiny.SRC,"walk"),(carry,{}))

    def test_other_field_and_unrelated_throws(self):
        text = tiny.SRC.replace("p.r = p.r + 1","p.r = p.r + 1\n    p.m = u + 1")
        self.assertEqual(tiny.read(text,0),dict(n=2,r=1))
        out,plan = t.emit(text,"walk")
        self.assertTrue(plan)
        row = text[:text.index("p.m = u")].count("\n")+1
        self.assertEqual(out.count(f',"overflow","{row}:11"'),2)

    def test_names_and_locations(self):
        source = (old.HERE/"profile.nova").read_text()
        text = "\n\n"+source
        for before,after in (("data","sequence"),("scan","process"),("step","visit"),("bytes","total")):
            text = text.replace(before,after)
        out,plan = t.emit(text,"process")
        info = plan["process"]["visit"]
        self.assertEqual(info["sites"]["total"],["66:15"])
        self.assertEqual(info["removed"],12)
        self.assertEqual(out.count(',"overflow","66:15"'),1)

    def test_series(self):
        with study():
            self.assertEqual(len(set(ALL)),14)
            for seed in SEEDS:
                seen,visits = Counter(),set()
                for s,i,cc,p,a,n,d in schedule(seed):
                    assert s==seed and d in ("AB","BA") and 0<=i<96
                    seen[i//8,cc,p,a,n,d] += 1
                    visits.add((i,cc,p,a,n))
                self.assertEqual(len(visits),10752)
                self.assertEqual(len(seen),2688)
                self.assertEqual(set(seen.values()),{4})
                orders = list(matrix.orders(seed))
                self.assertEqual(len(orders),72)
                for cc in base.CC:
                    times = [(j,n) for _,compiler,_,j,n in orders if compiler==cc]
                    self.assertEqual(set(times),{(j,n) for j in range(6) for n in NOVA})


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
