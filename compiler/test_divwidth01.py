"""Experimental transformation only. All other output stays unchanged."""
from pathlib import Path
import unittest

from compiler01 import Compiler, Error
from versus_c.divwidth.prepare import emit, Direct

HERE = Path(__file__).parent
LOOP = """while i<n {
        if i>0 && x%d==0 { return i }
        y=(x+i)%d
        i=i+1
    }"""
TEXT = """fn probe(n:usize,x:usize,d:usize)->usize {
    var y:usize=0
    var i:usize=0
    """ + LOOP + """
    return y
}
"""
MODES = ("lazy", "guarded")


class DirectTests(unittest.TestCase):
    def compare(self, text, count):
        ordinary = Compiler(text)
        base = ordinary.build(True)
        self.assertEqual(emit(text, "base")[0], base)
        for mode in MODES:
            with self.subTest(mode=mode):
                variant = Direct(text, mode)
                code = variant.build(True)
                self.assertEqual(len(variant.groups), count)
                for key in ("info", "lanes", "serial", "local_lanes"):
                    self.assertEqual(getattr(variant, key), getattr(ordinary, key))
                if not count:
                    self.assertEqual(code, base)
                    continue
                self.assertEqual(code.count(" = flow_mod("), 2*count)
                self.assertEqual(code.count("if (!nv_valid_"), (2 if mode=="lazy" else 0)*count)
                self.assertEqual(code.count("zero divisor"), base.count("zero divisor"))
                self.assertEqual(code.count(" ? flow_prepare("), (mode=="guarded")*count)
        return variant.groups

    def test_scopes(self):
        self.compare(TEXT, 1)
        self.compare(TEXT.replace(LOOP, LOOP+"\n"+LOOP), 2)
        self.compare(TEXT.replace(LOOP,"while true {\n"+LOOP+"\nbreak\n}"), 1)
        self.compare(TEXT.replace("y=(x+i)%d", "y=x%n+(x+i)%d+x%n"), 2)
        self.compare(TEXT.replace("i<n", "i<n && d>0"), 1)

    def test_refusals(self):
        for text in (
            TEXT.replace("x%d","x%n"), TEXT.replace("x%d","x/(d+0)"),
            TEXT.replace("x%d","x%(d+0)"),
            TEXT.replace("d:usize","z:usize").replace("var y", "var d=z\nvar y")
                .replace("i=i+1","d=d+1\ni=i+1"),
            TEXT.replace("x%d","x/d").replace("i<n","i<n && x%d>0"),
            TEXT.replace("y=(x+i)%d","while i<n { y=x%d\nbreak\n}"),
            TEXT.replace("usize","i32"),
            TEXT.replace("while i<n {", "loop { if i>=n { break }"),
        ):
            with self.subTest(text=text):
                self.compare(text, 0)

    def test_store_plan(self):
        for path, bodies in (("generalization/world.nova", 2),
                             ("queue/control/queue.nova", 1),
                             ("queue/solutions/nova1/queue.nova", 1)):
            groups = self.compare((HERE/path).read_text(), bodies)
            self.assertEqual({row["parameter"] for row in groups}, {"width"})
            self.assertEqual(sum(row["compact"] for row in groups), bodies-1)

    def test_diagnostics(self):
        for text in (TEXT.replace("i=i+1","d=i"), TEXT.replace("return y","return true"),
                     "fn set(a:&mut usize) { *a=0 }\n"+TEXT.replace("i=i+1","set(&mut d)")):
            with self.assertRaises(Error) as original:
                emit(text, "base")
            for mode in MODES:
                with self.assertRaises(Error) as candidate:
                    emit(text, mode)
                self.assertEqual(str(original.exception), str(candidate.exception))
