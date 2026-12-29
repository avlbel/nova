"""Control flow and refusals for joining returns."""
import unittest
from unittest.mock import patch

from edge_join import PROGRAM
import join


CALL = "finish(y, divisor, delta)"


class Admission(unittest.TestCase):
    def refuse(self, source, full=True):
        previous, _ = join.emit(source,"run",fold=False)
        if full:
            self.assertIn("slot_step(", previous)
        else:
            self.assertNotIn("slot_step(", previous)
        self.assertEqual(join.emit(source,"run"), (previous,{}))

    def test_renamed(self):
        for name in ("finish","adjust"):
            text = PROGRAM.replace("finish",name).replace("divisor","divided_by")
            code, plan = join.emit(text,"run")
            self.assertEqual((plan["target"],plan["sites"]), (name,3))
            self.assertEqual(code.count("goto "+join.LABEL+";"),2)
            self.assertEqual(code.count(join.LABEL+": ;"),1)
            old, _ = join.emit(text,"run",fold=False)
            self.assertEqual(old.count("slot_"+name+"(")-code.count("slot_"+name+"("),2)
            self.assertEqual(old[old.index("S_R fn_bump("):],code[code.index("S_R fn_bump("):])

    def test_position(self):
        self.refuse(PROGRAM.replace(CALL,"finish(y, delta, divisor)",1))

    def test_distinct_callee(self):
        self.refuse(PROGRAM.replace(CALL,"bump(y)",1))

    def test_computed_and_read(self):
        for arg in ("divisor+1","delta / gate","y.a"):
            with self.subTest(arg=arg):
                self.refuse(PROGRAM.replace(CALL,"finish(y, "+arg+", delta)"))

    def test_local_argument(self):
        sample = PROGRAM.replace("    var y = r\n    if y.left",
                                 "    var y = r\n    let x = divisor\n    if y.left")
        self.refuse(sample.replace(CALL,"finish(y, x, delta)"))

    def test_assignment(self):
        self.refuse(PROGRAM.replace("return "+CALL,"y = "+CALL+"\n            return y",1))

    def test_different_record_binding(self):
        self.refuse(PROGRAM.replace("return "+CALL,
                                   "var z = y\n            return finish(z, divisor, delta)",1))

    def test_ambiguous_role(self):
        self.refuse(PROGRAM.replace("        state = step",
                   "        state = bump(state)\n        state = step"),full=False)

    def test_collision(self):
        with patch.object(join,"LABEL","slot_step"):
            self.refuse(PROGRAM)

    def test_depth_refusal(self):
        with patch.object(join,"change",side_effect=RecursionError):
            self.refuse(PROGRAM)

    def test_single(self):
        self.refuse(PROGRAM.replace("            return "+CALL+"\n",""))


if __name__=="__main__":
    unittest.main()
