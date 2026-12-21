from pathlib import Path
import unittest
from unittest.mock import patch

import ir01
from nova01 import Compiler
from syntax01 import Error
from versus_c.llvm01 import (
    accumulate,
    borrow,
    descriptor,
    divisor,
    loops,
    owner,
    power,
    scalar,
    write,
)

HERE = Path(__file__).parent / "versus_c/llvm01"


class GraphTests(unittest.TestCase):
    def test_graph_only(self):
        def blocked(*args, **kwargs):
            raise AssertionError("C generation on direct path")

        text = (HERE / "owner.nova").read_text()
        read = "fn get(a:&Array<usize>)->usize{return a[0]}"
        mut = "fn put(a:&mut Array<usize>){a[0]=42}"
        mod = "fn f(n:usize)->bool{return n%7==0}"
        with (
            patch.object(Compiler, "build", blocked),
            patch.object(Compiler, "declarations", blocked),
            patch.object(Path, "read_text", blocked),
        ):
            self.assertIn("@main", owner.lower(text))
            self.assertIn("@fn_f", scalar.lower(mod, library=True))
            self.assertIn("@fn_f", loops.lower(mod, "multiple"))
            self.assertIn("@fn_get", borrow.lower(read, library=True))
            for lower in (accumulate.lower, accumulate.single, divisor.lower):
                self.assertIn("@fn_get", lower(read))
            self.assertIn("@fn_get", power.lower(read, "both"))
            self.assertIn("@fn_put", write.lower(mut))
            self.assertIn("@fn_put", descriptor.lower(mut, "snapshot"))

    def test_equivalent(self):
        for file in (
            "choose.nova",
            "compact.nova",
            "owner.nova",
            "write.nova",
            "borrow.nova",
        ):
            example = HERE.parents[1] / "examples/v01" / file
            text = (example if example.exists() else HERE / file).read_text()
            with self.subTest(file=file):
                old = ir01.optimize(text, compact=True, library=True)[1]
                new = ir01.checked_graphs(text, library=True)
                self.assertEqual(list(old), list(new))
                for name, g in new.items():
                    self.assertEqual(g.ops, old[name].ops)
                    self.assertEqual(g.regions, old[name].regions)
                    self.assertEqual(g.lifetimes, old[name].lifetimes)
                    self.assertEqual(g.uses, old[name].uses)
                    self.assertEqual(g.effects, old[name].effects)
                    self.assertFalse(any(g.f.lines))
                    self.assertTrue(all(v is None for v in g.f.comp.done.values()))

    def test_local_interval(self):
        text = """fn f(n:usize)->usize{
            var a=Array<usize>()
            a.push(n%251)
            return a[0]
        }"""
        ir = ir01.checked_graphs(text, library=True)["f"]
        self.assertEqual([v.interval for v in ir.ops if v.op == "index"], [(0, 250)])

    def test_unused_record_errors(self):
        for decl in (
            "struct A { x: Missing }",
            "struct A { x: A }",
            "struct A { b: B }\nstruct B { a: A }",
            "struct A { x: Array<usize> }",
            "struct A { x: &usize }",
            "struct A { x: String }",
        ):
            for expr in ("0", "unknown"):
                text = decl + "\nfn main()->i32{return " + expr + "}"
                with self.subTest(decl=decl, expr=expr):
                    with self.assertRaises(Error) as before:
                        Compiler(text).build()
                    with self.assertRaises(Error) as after:
                        ir01.checked_graphs(text)
                    self.assertEqual(str(before.exception), str(after.exception))
                    if expr == "unknown":
                        self.assertIn("unknown variable", str(after.exception))

    def test_record_order(self):
        text = "struct Outer { b: Inner }\nstruct Inner { x: usize }\nfn main()->i32{return 0}"
        ir = ir01.checked_graphs(text)
        self.assertEqual(ir["main"].f.comp.record_order, ["Inner", "Outer"])

    def test_errors(self):
        for text in (
            "",
            "fn f(){}",
            "fn main(x:i32)->i32{return x}",
            "fn main()->i32{return true}",
            "fn main()->i32{return f()} fn f()->i32{return f()}",
            "fn main()->i32{return unknown(7)}",
            "fn main()->i32{var a=Array<usize>()\nlet b=a\na.push(0)\nreturn 0}",
            "fn main()->i32{if true {return 1}}",
            "fn main()->i32{return a + b}",
        ):
            with self.subTest(text=text):
                with self.assertRaises(Error) as before:
                    ir01.optimize(text, compact=True, library=False)
                with self.assertRaises(Error) as after:
                    ir01.checked_graphs(text, library=False)
                self.assertEqual(str(before.exception), str(after.exception))
