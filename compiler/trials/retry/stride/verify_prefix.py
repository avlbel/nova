"""Regressions for copying the transition and its only non-leaf child."""
from unittest.mock import patch
import unittest

import prefix as q
from plain import edges,p


def sample():
    text = edges.program(3,2,1)
    return text.replace("fn step(", """fn load(r: R) -> R {
    var y = r
    y.c = y.c + 1
    return y
}
fn move(r: R, left: usize, right: usize) -> R {
    var y = r
    y = load(y)
    y.b = y.b + right
    return y
}
fn walk(r: R, left: usize, right: usize) -> R {
    return move(r, left, right)
}
fn step(""").replace("    var y = r\n    y.a", """    if right == 0 {
        return move(r, left, right)
    }
    var y = r
    y = load(y)
    y.a""").replace("y.c = y.c + 1\n    return y\n}\nfn scan",
                     "return move(y, left, right)\n}\nfn scan")


class Prefix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wallet = p.speed.module("batch",p.speed.inputs()[0])

    def test_exact_budget(self):
        full = q.duplicate(self.wallet,"batch")
        self.assertEqual(full,q.duplicate(self.wallet,"batch",budget=815,words=1))
        self.assertIsNone(q.duplicate(self.wallet,"batch",budget=814,words=1))
        self.assertIsNone(q.duplicate(self.wallet,"batch",budget=815,words=0))
        _,new,info = full
        self.assertEqual(info["selected"],["dispatch","apply_event"])
        self.assertEqual((info["lines"],info["words"]),(815,1))
        self.assertEqual(new.count("cold_slot_dispatch("),3)
        self.assertNotIn("cold_slot_clear_hold",new)

    def test_selection(self):
        for name in ("move","different"):
            text = sample().replace("move",name)
            raw,new,info = q.duplicate(text,"scan")
            self.assertEqual(info["selected"],[name,"step"])
            self.assertEqual(new.count("cold_slot_"+name+"("),3)
            self.assertNotIn("cold_slot_load",new)
            self.assertEqual(new.split("S_R fn_scan(")[1],raw.split("S_R fn_scan(")[1])
        self.assertIsNone(q.duplicate(sample().replace("return move(y,","return walk(y,"),"scan"))

    def test_leaf(self):
        _,new,info = q.duplicate(edges.program(3,1,2),"scan")
        self.assertEqual(info["selected"],["step"])
        self.assertEqual(new.count("cold_slot_step("),2)
        self.assertIsNone(q.duplicate(edges.program(3,1,2),"missing"))

    def test_refusal(self):
        text = sample()
        old,_ = q.emit(text,"scan","carry")
        for raw in (old+"cold_slot_z",old.replace("slot_step(","slot_other(",1),
                    old.replace("slot_move(","slot_another(",1)):
            with patch.object(q,"emit",return_value=(raw,{"stride":3})):
                self.assertIsNone(q.duplicate(text,"scan"))
        self.assertIsNone(q.duplicate(text.replace("i = i + 1","i = i + 2"),"scan"))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
