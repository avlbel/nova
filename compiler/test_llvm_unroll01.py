"""An unroll request must not weaken the checked neighbor proof."""

import unittest

from versus_c.llvm01 import stage_cases, unroll

CODE = stage_cases.sources()["adjacent"]


class UnrollTests(unittest.TestCase):
    def setUp(self):
        self.p = unroll.Profile()

    def test_only_back_edge(self):
        for text in (
            CODE,
            CODE.replace("read", "idx").replace("stock", "code"),
            CODE.replace("items[read + 1]", "items[read + 2]"),
        ):
            plain = self.p.lower(text, "current")
            for mode in unroll.CANDIDATES:
                out = self.p.lower(text, mode)
                self.assertEqual(out.count(", !llvm.loop !0"), 1)
                body, meta = out.split("!0 = distinct")
                self.assertEqual(body.replace(", !llvm.loop !0", ""), plain)
                self.assertIn(
                    "llvm.loop.unroll.disable"
                    if mode == "single"
                    else 'llvm.loop.unroll.count", i32 4',
                    meta,
                )
                (edge,) = [line for line in body.splitlines() if "!llvm.loop" in line]
                target = edge.split("%")[1].split(",")[0]
                self.assertLess(body.index("\n" + target + ":"), body.index(edge))

    def test_no_proof(self):
        modules = stage_cases.sources()
        for text in (
            CODE.replace("return write", "return read"),
            CODE.replace("read + 1 <", "read + 2 <"),
            CODE.replace("id: i32", "id: bool"),
            *(modules[k] for k in ("flags", "interval", "refusal")),
        ):
            for mode in unroll.CANDIDATES:
                self.assertEqual(
                    self.p.lower(text, mode), self.p.lower(text, "current")
                )

    def test_distinct_loops(self):
        extra = CODE[CODE.index("fn work(") :].replace("fn work(", "fn copy(")
        ir = self.p.lower(CODE + "\n" + extra, "quad")
        self.assertEqual(ir.count("!llvm.loop !"), 2)
        self.assertIn("!1 = distinct !{!1,", ir)
