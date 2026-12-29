"""Check the replay with synthetic counters, including independent AB and BA."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import time_controls as t
from run import study


class External(unittest.TestCase):
    def test_schedule(self):
        for seed in t.SEEDS:
            data = list(t.schedule(seed))
            self.assertEqual(len(data), 3840)
            for i in range(t.COUNT):
                segment = [line[2:-1] for line in data if line[1]==i]
                self.assertEqual(len(set(segment)), 160)
            for group in set(line[2:-1] for line in data):
                self.assertEqual(sum(r[2:-1]==group and r[-1]=="AB" for r in data), 12)

    def test_replay(self):
        with study(), TemporaryDirectory() as work, patch.object(t, "COUNT", 2):
            out = Path(work)
            (out/"env.json").write_text(json.dumps(dict(start="a",end="b",affinity=[0])))
            rows = [dict(task=x,cc=y,block=b,name=n,source=t.speed.digest(b"x"),sha="a"*64,
                         build_ns=12,bytes=1,object="") for x,y,b,n in t.keys()]
            for seed in t.speed.SEEDS:
                t.speed.save_csv(out/f"builds-{seed}.csv",
                                 [dict(r,seed=seed) for r in rows if r["name"] not in t.other.OTHERS])
            for seed in t.SEEDS:
                t.speed.save_csv(out/f"builds-{seed}.csv", [dict(r,seed=seed) for r in rows])
                t.speed.save_csv(out/f"warm-{seed}.csv",
                                 [dict(r,seed=seed,part=p,ns=1,wall=2,kib=9)
                                  for r in rows for p in t.bench.PARTS])
                pairs = [dict(seed=s,round=i,task=x,cc=y,block=b,name=n,part=p,order=o,
                              a_ns=10,b_ns=11 if o=="AB" else 9,a_wall=15,b_wall=15,a_kib=1,b_kib=2)
                         for s,i,x,y,b,n,p,o in t.schedule(seed)]
                last = out/f"pairs-{seed}.csv"
                t.speed.save_csv(last, pairs)
            raw = dict.fromkeys(t.keys(), "x")
            cells = t.verify(out, raw, {}, out)
            self.assertEqual(len(cells), 320)
            self.assertTrue(all(r["ratio"] == 1 and r["peak"] == 9 for r in cells))
            self.assertTrue(all(r["worst_order"] == 1.1 and r["controls"] == 0
                                for r in t.summary(cells)))
            last.write_bytes(last.read_bytes().rsplit(b"\n", 2)[0]+b"\n")
            with self.assertRaises(ValueError):
                t.verify(out, raw, {}, out)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
