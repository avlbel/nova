"""Exercise the independent fallback replay against disposable copies of the logs."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import plain_report as r


class Supplement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = r.refs(r.HERE/"plain-checks",r.augmented())

    def test_orders(self):
        costs = list(r.prices(r.HERE/"plain-cost",self.db))
        rows = list(r.runtime(r.HERE/"plain-time",self.db))
        self.assertEqual(len(costs),96)
        self.assertEqual(len(rows),240)
        self.assertEqual(sum(row["name"]==r.NAME for row in rows),192)

    def test_damage(self):
        for name,field,value in [
            ("times","object","bad"), ("times","position","2"),
            ("pairs","part","swap"), ("pairs","b_wall","0"),
            ("warm","ns","0"), ("builds","sha","1"*64),
            ("builds","bytes","1"), ("builds","source","bad"),
            ("pairs",None,None), ("times",None,None),
        ]:
            with self.subTest(name=name,field=field), TemporaryDirectory() as work:
                build = name=="times"
                base = r.HERE/("plain-cost" if build else "plain-time")
                filename = name+"-"+str(r.COMPILE[0] if build else r.SEEDS[0])+".csv"
                path = Path(work)/filename
                rows = r.table(base/filename)
                if field:
                    rows[0][field] = value
                else:
                    rows.pop()
                r.save_csv(path,rows)
                read = r.table
                with patch.object(r,"table",lambda p:read(path if p==base/filename else p)):
                    with self.assertRaises(AssertionError if field else ValueError):
                        list((r.prices if build else r.runtime)(base,self.db))

    def test_limits(self):
        prices = [dict(name=r.NAME,size=1.5,to_stock=2.) for _ in range(24)]
        rows = [dict(base=a,name=n,ratio=(1.1 if n==r.NAME and a in r.BASIC[:2] else 1.05),
                     peak=32768,missing=False) for a,n in r.PAIRS for _ in range(48)]
        status = r.status(prices,rows)
        self.assertTrue(all(status[k] for k in ("both_c","rss","build","size")))
        self.assertEqual((status["controls"],status["regression"]),(0,0))
        rows[0].update(ratio=.949,missing=True)
        rows[-1]["ratio"] = 1.051
        rows[48]["ratio"] = 1.101
        prices[-1].update(size=1.501,to_stock=2.001)
        status = r.status(prices,rows)
        self.assertFalse(any(status[k] for k in ("both_c","rss","build","size")))
        self.assertEqual((status["controls"],status["regression"]),(1,1))
        with self.assertRaises(AssertionError):
            r.status(prices,rows[:-1])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
