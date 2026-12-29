"""Small scorekeeping and matched-design checks with no native execution."""
from itertools import product
import unittest

from outcome_flights import (MODES, adjust, comparisons, counted, exact,
                             ratio)


class Outcomes(unittest.TestCase):
    def test_exact(self):
        for d in ([0], [1,-1,0,2], [-3,-3,-3], [3,0,3,-4,-1]):
            want = sum(abs(sum(k*x for k,x in zip(signs,d))) >= abs(sum(d))
                       for signs in product([-1,1],repeat=len(d)))
            self.assertEqual(exact(d),want)
        self.assertEqual(exact([0]*18),2**18)

    def test_holm(self):
        data = [dict(p=p) for p in (.03,.9,.025)]
        adjust(data)
        for row,x in zip(data,(.075,.9,.075)):
            self.assertAlmostEqual(row["holm"],x)

    def test_undefined(self):
        self.assertIsNone(ratio(123,0))
        self.assertEqual(ratio(0,2),0)
        a = dict(seat="p", mode="base", commit="", complete=0, stale=0, input=5,
                 output=3, edits=0, errors=0)
        row, = counted([a],[],{})
        self.assertEqual((row["tokens"],row["correct"],row["first"],row["recovery"]),(8,0,0,""))

    def test_rejection(self):
        a = dict(seat="p", mode="base", commit="z", complete=1, stale=1, input=4,
                 output=3, edits=3, errors=1)
        edits = [dict(seat="p",phase=t,sha=s,chain=0,base=v,elseif="ok",accepted=int(v=="ok"))
                 for t,s,v in (("first","x","E_SYNTAX"),("first","y","ok"),("final","z","ok"))]
        row, = counted([a],edits,{"x":True,"y":True,"z":False})
        self.assertEqual((row["first"],row["recovery"],row["correct"]),(0,1,0))
        self.assertEqual((row["fixed_base"],row["fixed_elseif"]),(0,1))

    def test_matched(self):
        rows = [dict(triad=t,mode=m,tokens=10*t+i,first=1)
                for t in range(3) for i,m in enumerate(MODES)]
        result = list(comparisons(rows))
        self.assertEqual([x["numerator"] for x in result],[2,2,2,8,8,8])
        with self.assertRaises(AssertionError):
            list(comparisons(rows[:-1]))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
