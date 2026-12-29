"""Shape checks and lossless refusal of a tagged terminal call."""
from unittest.mock import patch
import unittest

import route
from route_edges import PROGRAM
from join import emit as join


class Selection(unittest.TestCase):
    def refuse(self,text):
        original,_ = join(text,"run")
        self.assertIn("slot_step(",original)
        self.assertEqual(route.emit(text,"run"),(original,{}))

    def test_selected(self):
        for scalar,plain in (("credit","mark"),("extra","zero")):
            text = PROGRAM.replace("credit",scalar).replace("mark",plain)
            code,plan = route.emit(text,"run")
            self.assertEqual(plan,dict(root="step",routes=4,joined=True,
                                        leaves={scalar:True,plain:False},
                                        copies=1,fields=1,lines=114))
            for leaf in scalar,plain:
                self.assertEqual(code.count("slot_"+leaf+"("),2)
            self.assertIn("if (exit_value.has_arg)",code)
            self.assertIn("slot_"+scalar+"(slot,exit_value.arg);",code)
            self.assertIn("slot_"+plain+"(slot);",code)
            self.assertNotIn("slot_north(",code)
            self.assertIn("return route_north(",code)
            self.assertEqual(route.emit(text,"run",route=False)[0],join(text,"run")[0])

    def test_no_join(self):
        text = PROGRAM.replace("select_path(y, mode, d, e)","select_path(y, mode, e, d)",1)
        code,plan = route.emit(text,"run")
        self.assertFalse(plan["joined"])
        self.assertEqual(code.count("return route_select_path("),2)

    def test_single_user(self):
        self.refuse(PROGRAM.replace("return mark(r)","return credit(r, 0)"))

    def test_third_leaf(self):
        self.refuse(PROGRAM.replace("return mark(r)","return scale(r, d)"))

    def test_no_terminal(self):
        self.refuse(PROGRAM.replace("return mark(r)","return r"))

    def test_intermediate_consumed(self):
        self.refuse(PROGRAM.replace("return mark(r)","return mark(north(r, mode, d))"))

    def test_leaf_in_argument(self):
        self.refuse(PROGRAM.replace("return mark(r)","return mark(credit(r, 0))"))

    def test_scalar_count(self):
        text = PROGRAM.replace("fn credit(r: R,", "fn credit(r: R, unused: usize,")
        self.refuse(text.replace("credit(scale(r, d),","credit(scale(r, d), 0,"))

    def test_helpers(self):
        self.refuse(PROGRAM.replace("var y = r","var y = r\n    y = scale(y, 1)",1))

    def test_occupied(self):
        for attr in ("PREFIX","RESULT"):
            with patch.object(route,attr,"slot_"):
                self.refuse(PROGRAM)

    def test_budget(self):
        with patch.object(route,"end_function",return_value="\n"*32769):
            self.refuse(PROGRAM)

    def test_duplicate_roots(self):
        text = PROGRAM.replace("        mode = (", "        state = mark(state)\n        mode = (")
        code,plan = route.emit(text,"run")
        self.assertEqual((code,plan),join(text,"run"))
        self.assertNotIn("slot_",code)


if __name__=="__main__":
    unittest.main()
