"""Audit the archived disassembly summaries and inlining decisions without compiling C."""
from collections import Counter
from copy import deepcopy
from itertools import product
import json
import unittest

from compare_iso import ARMS, HERE, compare, load, p
import remarks


def audit(rows, logs, summary):
    assert list(compare(rows))==summary
    objects = {(row["name"],row["cc"],row["block"]):row for row in rows}
    previous = {}
    for key,record in zip(product(ARMS,p.CC,range(6)),logs,strict=True):
        name,cc,b = key
        obj = objects[key]
        assert (name,cc,b)==(record["name"],record["cc"],record["block"])
        assert obj["object"]==record["object"]
        calls = Counter(dst for _,op,dst in obj["edges"] if op in ("call","callq"))
        assert dict(calls)==obj["calls"]
        assert all(0<=off<obj["owner_bytes"] for off,_,_ in obj["edges"])
        assert all(dst and not dst.startswith("?") for _,_,dst in obj["edges"])
        lines,result = (remarks.gcc if cc=="gcc" else remarks.clang)(record["lines"])
        assert lines==record["lines"] and result==record["result"]
        symbol = "slot_dispatch.part.0" if cc=="gcc" else "slot_dispatch"
        actual = obj["calls"].get(symbol,0)
        expected = 2-len(result["fragment"]) if cc=="gcc" else int(not result["inlined"])
        assert record["calls"]==actual==expected
        fingerprint = (result,obj["entry"],obj["owner_bytes"],obj["calls"])
        assert previous.setdefault((name,cc),fingerprint)==fingerprint


class Isolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def read(name):
            return list(map(json.loads,(HERE/name).read_text().splitlines()))
        cls.data = (list(load(HERE/"isolated")),read("remarks.jsonl"),read("isolated/summary.jsonl"))

    def test_archive(self):
        audit(*self.data)

    def test_incomplete(self):
        for i in range(3):
            with self.subTest(table=i):
                parts = deepcopy(self.data)
                parts[i].pop()
                with self.assertRaises((AssertionError,ValueError)):
                    audit(*parts)

    def test_crossed(self):
        for i in range(3):
            with self.subTest(table=i):
                parts = deepcopy(self.data)
                parts[i][0],parts[i][1] = parts[i][1],parts[i][0]
                with self.assertRaises(AssertionError):
                    audit(*parts)

    def test_changed_evidence(self):
        for i,k,f,v in [(0,0,"calls",{}),(1,0,"object","0"*64),(0,0,"entry",["unknown"]),
                        (1,0,"calls",100),(1,0,"lines",[]),(1,6,"lines",[]),
                        (1,6,"result",{}),(2,-1,"matches",24)]:
            with self.subTest(table=i,key=k,field=f):
                parts = deepcopy(self.data)
                parts[i][k][f] = v
                with self.assertRaises((AssertionError,ValueError)):
                    audit(*parts)

    def test_distinguish_clone(self):
        # A successfully inlined fragment under the slow branch cannot
        # count as the one missing from the fast branch.
        gcc = self.data[1][0]
        apply, = gcc["result"]["apply"]
        self.assertIn("slot_apply_event/",apply)
        lines = [line for line in gcc["lines"] if "Inlined slot_dispatch.part.0/" not in line
                 or not any("into "+callee+" " in line for callee in gcc["result"]["dispatch"])]
        self.assertTrue(any("Inlined slot_dispatch.part.0/" in line for line in lines))
        self.assertFalse(remarks.gcc(lines)[1]["fragment"])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
