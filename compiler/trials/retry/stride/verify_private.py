"""Source and report boundary tests for duplicated closed handlers."""
import unittest
from unittest.mock import patch

import compare_private as score
import private as probe


class Private(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = probe.p.speed.module("batch",probe.p.speed.inputs()[0])

    def test_limit(self):
        full = probe.duplicate(self.text,"batch")
        info = full[2]
        self.assertEqual((info["lines"],info["fields"],info["copies"]),(623,1,0))
        self.assertEqual(full,probe.duplicate(self.text,"batch",budget=1246,words=2))
        self.assertIsNone(probe.duplicate(self.text,"batch",budget=1245,words=2))
        self.assertIsNone(probe.duplicate(self.text,"batch",budget=1246,words=1))
        self.assertIsNone(probe.duplicate(self.text,"absent"))

    def test_unknown_text(self):
        old,new,meta = probe.duplicate(self.text,"batch")
        self.assertEqual(old.split("S_Wallet fn_batch(")[1],new.split("S_Wallet fn_batch(")[1])
        self.assertEqual(meta["definitions"],18)
        with self.assertRaises(KeyError):
            probe.apply(old+" altered","batch")

    def test_collision(self):
        old,_,_ = probe.duplicate(self.text,"batch")
        with patch.object(probe,"emit",return_value=(old+"cold_slot_x();",{"stride":2})):
            with self.assertRaises(AssertionError):
                probe.duplicate(self.text,"batch")

    def test_aliases(self):
        self.assertEqual(score.destination("cold_slot_a|slot_a"),"slot_a")
        self.assertEqual(score.destination("cold_slot_b|slot_a"),"slot_a|slot_b")
        self.assertEqual(score.destination("fn_a|cold_slot_a"),"fn_a|slot_a")
        self.assertEqual(score.destination("cold_fn_a"),"cold_fn_a")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
