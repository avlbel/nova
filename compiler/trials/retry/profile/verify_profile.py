"""Small independent results and schedule mutations. No native compiler needed."""
from collections import Counter
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from model import truth
import duration as d


class Profile(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(truth(b""), (0,)*16)
        self.assertEqual(truth(b"_A9\n\n\x80 b\txy"),
                         (11,2,6,6,0,1,3,2,3,1,1,1,3,1,2,1))
        self.assertEqual(truth(b"A\r\n_"), (4,1,1,2,2,0,2,1,1,1,0,1,0,1,0,0))
        self.assertEqual(truth(b"A4__g"), (5,0,5,5,0,0,1,5,5,0,1,1,1,2,0,0))

    def test_balance(self):
        for seed in d.SEEDS:
            for cc in d.CC:
                grid = [[k[-1] for k in d.orders(seed) if k[1:3]==(cc,i)] for i in range(4)]
                self.assertEqual([sorted(col) for col in zip(*grid)],[sorted(d.NOVA)]*4)
                self.assertEqual(Counter((a,b) for row in grid for a,b in zip(row,row[1:])),
                                 Counter(permutations(d.NOVA,2)))
            self.assertEqual(Counter(k[2:] for k in d.schedule(seed)),
                             Counter({(*g,o):15 for g in d.groups() for o in ("AB","BA")}))

    def test_replay(self):
        with patch.object(d,"ROUNDS",2), TemporaryDirectory() as work:
            folder, seed = Path(work), d.SEEDS[0]
            refs = {(cc,n):dict(source="x",object="y",text=10) for cc in d.CC for n in d.ALL}
            d.save_csv(folder/f"costs-{seed}.csv",
                       [dict(seed=s,cc=c,square=i,position=j,name=n,ns=1,object="y")
                        for s,c,i,j,n in d.orders(seed)])
            d.save_csv(folder/f"builds-{seed}.csv",
                       [dict(cc=c,name=n,seed=seed,source="x",object="y",text=10,sha="1"*64,
                             bytes=20,build_ns=1) for c,n in refs])
            d.save_csv(folder/f"warm-{seed}.csv",
                       [dict(cc=c,name=n,part=p,seed=seed,kib=10,ns=1,wall=1)
                        for c,n in refs for p in d.PARTS])
            dest = folder/f"pairs-{seed}.csv"
            d.save_csv(dest, [dict(seed=s,i=i,cc=c,part=p,a=a,b=n,order=o,
                                  a_kib=1,b_kib=1,a_ns=2,b_ns=3 if o=="AB" else 1,a_wall=3,b_wall=3)
                              for s,i,c,p,a,n,o in d.schedule(seed)])
            _, cells, costs = d.observations(folder,seed,refs)
            self.assertEqual((len(cells),len(costs)),(52,8))
            self.assertTrue(all(r["peak"]==10 and r["ratio"]==1 for r in cells))
            data = dest.read_text().splitlines(True)
            dest.write_text("".join(data[:-1]))
            with self.assertRaises(ValueError):
                d.observations(folder,seed,refs)
            dest.write_text("".join(data[:1]+data[2:3]+data[1:2]+data[3:]))
            with self.assertRaises(AssertionError):
                d.observations(folder,seed,refs)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
