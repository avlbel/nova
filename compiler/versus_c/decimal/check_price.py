"""Small deterministic prices. No installed C tools required."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import price as p


class Costs(unittest.TestCase):
    def test_gate(self):
        before = p.compare.digits01.digits
        sources,manifest = p.prepare()
        self.assertIs(p.compare.digits01.digits,before)
        self.assertEqual(len(sources),20)
        self.assertEqual(Counter(item["decision"]["applied"] for item in manifest),
                         {True:6,False:14})
        for task in p.TASKS:
            a = sources[task,"padded","base"]
            b = sources[task,"padded","value"]
            self.assertNotEqual(a[1],b[1])
            self.assertIsNone(a[2].get("variant"))
            self.assertEqual(b[2]["variant"],"window")

    def test_synthetic(self):
        with TemporaryDirectory() as work, patch.object(p.sp,"run",side_effect=AssertionError):
            folder = Path(work)
            seed = p.SEEDS[0]
            m = p.metadata(seed,p.prepare()[1])
            path = folder/"pairs.csv"
            rows = [dict(**r,ns0=100,ns1=110,cpu0=90,cpu1=95) for r in p.schedule(seed)]
            self.assertEqual(len(rows),768)
            self.assertNotEqual(list(p.schedule(seed)),list(p.schedule(p.SEEDS[1])))
            for i,bad in enumerate(("","ab","time","missing","hash")):
                new = folder/str(i)
                new.mkdir()
                data = [r.copy() for r in rows]
                if bad=="ab":
                    data[0]["flip"] ^= 1
                elif bad=="time":
                    data[-1]["ns0"] = 0
                elif bad=="missing":
                    data.pop()
                path = new/"pairs.csv"
                p.native.write(path,data)
                p.save(new/"env.json",dict(**m,pairs="0" if bad=="hash" else p.digest(path.read_bytes())))
                if bad:
                    with self.assertRaises((AssertionError,ValueError)):
                        p.replay(new,seed)
                else:
                    _,groups = p.replay(new,seed)
                    self.assertEqual(len(groups),28)
                    self.assertEqual({t[0] for group in groups.values() for t in group},{1.10})


if __name__=="__main__":
    unittest.main()
