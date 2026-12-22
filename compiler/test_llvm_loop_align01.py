"""An alignment request on a loop must be scoped like the unroll request."""

import unittest
from versus_c.llvm01 import loop_hint, stage_cases


class LoopAlignment(unittest.TestCase):
    def setUp(self):
        self.p = loop_hint.Profile()
        self.source = stage_cases.sources()["adjacent"]

    def test_exact_scope(self):
        extra = self.source[self.source.index("fn work(") :].replace(
            "fn work(", "fn alternate("
        )
        text = self.source + "\nfn helper(x: usize) -> usize { return x }\n" + extra
        for mode, base in (("loop64", "quad"), ("both64", "aligned")):
            ir = self.p.lower(text, mode)
            self.assertEqual(ir.count(loop_hint.HINT), 2)
            self.assertEqual(ir.replace(loop_hint.HINT, ""), self.p.lower(text, base))
        ir = self.p.lower(text, "entry64")
        self.assertEqual(ir.count(" align 64 {"), 2)
        self.assertEqual(
            ir.replace(" align 64 {", " align 32 {"), self.p.lower(text, "aligned")
        )
        self.assertNotIn(loop_hint.HINT, ir)

    def test_no_proof(self):
        for text in (
            self.source.replace("return write", "return read"),
            stage_cases.sources()["refusal"],
        ):
            for mode in loop_hint.EXTRAS:
                self.assertEqual(self.p.lower(text, mode), self.p.lower(text, "quad"))
