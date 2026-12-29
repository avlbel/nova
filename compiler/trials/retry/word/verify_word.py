"""The return code must be disjoint on all paths, including unreachable-looking branches."""
import unittest
from unittest.mock import patch

import word
from word_edges import PROGRAM,MAX,tagged


class Codes(unittest.TestCase):
    def refuse(self,source):
        previous,plan = tagged(source,"run")
        self.assertTrue(plan)
        self.assertEqual(word.emit(source,"run"),(previous,{}))

    def test_sentinel(self):
        for old,new,want in [(0,2,0),(1,3,1),(3,2,3),(3,1,2)]:
            code = PROGRAM.replace("credit(scale(r, d), "+str(old)+")",
                                   "credit(scale(r, d), "+str(new)+")")
            if old==1:
                code = PROGRAM.replace("credit(scale(r, e), 1)","credit(scale(r, e), 3)")
            unit,info = word.emit(code,"run")
            self.assertEqual(info["sentinel"],want)
            self.assertEqual(info["sites"],4)
            self.assertNotIn(want,info["codes"])
            self.assertIn(MAX,info["codes"])
            self.assertNotIn(word.route.RESULT,unit)

    def test_bound(self):
        with patch.object(word,"LIMIT",3):
            self.refuse(PROGRAM)
        with patch.object(word,"LIMIT",4):
            self.assertEqual(word.emit(PROGRAM,"run")[1]["sentinel"],2)

    def test_computed(self):
        for value in ("mode","r.b","3+1","mode / d"):
            self.refuse(PROGRAM.replace("credit(scale(r, d), 3)","credit(scale(r, d), "+value+")"))

    def test_renamed(self):
        src = PROGRAM.replace("mark","first").replace("credit","second")
        self.assertEqual(word.emit(src,"run")[1]["sentinel"],2)

    def test_fallback(self):
        code = PROGRAM.replace("return mark(r)","return r")
        self.assertEqual(word.emit(code,"run"),tagged(code,"run"))

    def test_damaged_control(self):
        c = word.join.Capture(PROGRAM,opt_ranges=True)
        result,info = word.route.prepare(c,"run")
        line = word.VALUE.search(result)[0]
        for amended in (result.replace(line,"",1),result.replace(line,line+"\n"+line,1),
                        result.replace(word.PLAIN,"",1),result.replace(word.HEADER,"",1)):
            with self.assertRaises(word.passing.Skip):
                word.encode(c,amended,info)


if __name__=="__main__":
    unittest.main()
