"""An alignment hint belongs only to a function with a proved loop."""

import unittest
from versus_c.llvm01 import align_hint, stage_cases


class Alignment(unittest.TestCase):
    def setUp(self):
        self.p = align_hint.Profile()
        self.samples = stage_cases.sources()
        self.source = self.samples["adjacent"]

    def test_asan_keeps_alignment(self):
        from versus_c.llvm01.varied_cases import sanitize_ir

        for mode in ("llvm", "quad", "aligned"):
            ir = self.p.lower(self.source, mode)
            out = sanitize_ir(ir)
            self.assertEqual(out.count(" sanitize_address "), 1)
            self.assertEqual(out.replace(" sanitize_address", ""), ir)

    def test_scoped(self):
        extra = self.source[self.source.index("fn work(") :].replace(
            "fn work(", "fn copy("
        )
        helper = "fn pre(x: usize) -> usize { return x }"
        text = self.source + "\n" + helper + "\n" + extra
        ir = self.p.lower(text, "aligned")
        headers = [x for x in ir.splitlines() if x.startswith("define ")]
        self.assertEqual(["align 32" in x for x in headers], [True, False, True])
        self.assertEqual(ir.replace(" align 32", ""), self.p.lower(text, "quad"))

    def test_refusal(self):
        for text in (
            self.source.replace("return write", "return read"),
            *(self.samples[k] for k in ("refusal", "flags", "interval")),
        ):
            self.assertEqual(self.p.lower(text, "aligned"), self.p.lower(text, "quad"))

    def test_mixed(self):
        other = (
            self.source[self.source.index("fn work(") :]
            .replace("fn work(", "fn copy(")
            .replace("return write", "return read")
        )
        ir = self.p.lower(self.source + "\n" + other, "aligned")
        self.assertEqual(ir.count(" align 32"), 1)
        self.assertNotIn(" align 32", ir.split("@fn_copy(")[1])
